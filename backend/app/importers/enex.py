"""Import Evernote .enex exports: notes, their attachments, tags and dates."""

import base64
import hashlib
import html
import logging
import re
import sqlite3
import warnings
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import BinaryIO

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
from lxml import etree

from .. import items
from ..article import reformat_evernote_clip
from ..clipper import flatten_layout_tables
from ..db import connect, transaction
from .run import Run

log = logging.getLogger(__name__)


# ENML is XHTML; parsing it as HTML is deliberate so en-* tags survive as plain elements.
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)


def _date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%Y%m%dT%H%M%SZ").strftime("%Y-%m-%dT%H:%M:%S+00:00")
    except ValueError:
        return None


BLOCKS = {"div", "p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table", "blockquote", "pre", "hr"}


def _todos(soup: BeautifulSoup, root) -> None:
    """Turn Evernote to-dos into the editor's checklists. Evernote puts each on its own line, usually as
    <div><en-todo checked="true"/>text</div>; consecutive ones become one list."""
    for todo in root.find_all("en-todo"):
        item = soup.new_tag("li", attrs={"data-type": "taskItem",
                                         "data-checked": "true" if todo.get("checked") == "true" else "false"})
        para = soup.new_tag("p")
        item.append(para)
        line = todo.parent
        if line is not root and line.name in {"div", "p"} and not line.find(BLOCKS) and len(line.find_all("en-todo")) == 1:
            for child in [c for c in line.contents if c is not todo]:
                para.append(child.extract())
            anchor = line
        else:
            # A to-do loose in the note: its text runs to the next line break, block or to-do.
            for sib in list(todo.next_siblings):
                if getattr(sib, "name", None) in BLOCKS | {"br", "en-todo"}:
                    break
                para.append(sib.extract())
            anchor = todo
        # Line breaks and blank text between this to-do and a list just before it don't split the list.
        skipped, prev = [], anchor.previous_sibling
        while prev is not None and (getattr(prev, "name", None) == "br" or (prev.name is None and not str(prev).strip())):
            skipped.append(prev)
            prev = prev.previous_sibling
        if prev is not None and getattr(prev, "name", None) == "ul" and prev.get("data-type") == "taskList":
            for node in skipped:
                node.extract()
            prev.append(item)
            anchor.decompose()
        else:
            box = soup.new_tag("ul", attrs={"data-type": "taskList"})
            box.append(item)
            anchor.replace_with(box)


TASK_GROUP = re.compile(r"<div[^<>]*--en-task-group:\s*true[^<>]*>", re.IGNORECASE)


def _with_tasks(content: str, note: etree._Element) -> str:
    """The note's text with its Evernote tasks in it. The export keeps them beside the text, which only marks where
    each group of them goes; here they become to-dos in that place, as Evernote's older ones are."""
    groups: dict[str, list[etree._Element]] = {}
    for task in sorted(note.findall("task"), key=lambda t: t.findtext("sortWeight") or ""):
        if (task.findtext("title") or "").strip():
            groups.setdefault((task.findtext("taskGroupNoteLevelID") or "").lower(), []).append(task)
    if not groups:
        return content

    def lines(tasks: list[etree._Element]) -> str:
        out = []
        for t in tasks:
            due = _date(t.findtext("dueDate"))
            out.append(f'<div><en-todo checked="{"true" if t.findtext("taskStatus") == "completed" else "false"}"/>'
                       f'{html.escape(t.findtext("title").strip())}{f" (due {due[:10]})" if due else ""}</div>')
        return "".join(out)

    def place(m: re.Match) -> str:
        group = re.search(r"--en-id:\s*([\w-]+)", m[0])
        return lines(groups.pop(group[1].lower(), [])) + m[0] if group else m[0]

    content = TASK_GROUP.sub(place, content)
    # Any whose place isn't marked go at the end, rather than nowhere.
    left = "".join(lines(tasks) for tasks in groups.values())
    return content.replace("</en-note>", f"{left}</en-note>") if left else content


def _enml_to_html(enml: str, media: dict[str, tuple[str, str, str]], flatten: bool = True) -> str:
    """Convert ENML to plain HTML, pointing <en-media> at stored files. media maps md5 -> (file_id, mime, name).
    `flatten` turns layout tables into plain blocks; a web clip keeps them, to keep its layout."""
    soup = BeautifulSoup(enml, "lxml")
    root = soup.find("en-note") or soup.body or soup
    for el in root.find_all("en-media"):
        ref = media.get((el.get("hash") or "").lower())
        if not ref:
            el.decompose()
            continue
        file_id, mime, name = ref
        url = f"/api/files/{file_id}/content"
        if mime.startswith("image/"):
            new = soup.new_tag("img", src=url, alt=name)
        else:
            new = soup.new_tag("a", href=url, **{"data-file-id": file_id})
            new.string = f"📎 {name}"
        el.replace_with(new)
    _todos(soup, root)
    if flatten:
        flatten_layout_tables(root)
    for el in root.find_all("en-crypt"):
        el.replace_with("[encrypted content]")
    root.name = "div"
    return root.decode_contents()


def import_enex(stream: BinaryIO, notebook_name: str | None = None, run: Run | None = None) -> dict:
    run = run or Run()
    before = run.counts
    with transaction() as c:
        notebook_id = run.notebook(c, notebook_name) if notebook_name else None

    for _event, note in etree.iterparse(
        # huge_tree because attachments are base64 text nodes over lxml's 10 MB default; entities stay unexpanded.
        stream, tag="note", huge_tree=True, recover=True, resolve_entities=False, no_network=True,
    ):
        title = (note.findtext("title") or "Untitled").strip()
        try:
            saved = _import_note(note, title, notebook_id, run)
        except (sqlite3.OperationalError, OSError):
            # Storage or the database is down: fail the job so it retries, rather than skipping every note.
            raise
        except Exception:
            # One bad note mustn't stop the rest of a large export.
            log.exception("skipped a note that could not be imported: %r", title)
            saved = False
        if saved:
            run.created += 1
        else:
            run.skipped += 1
        note.clear()
    return {k: n - before[k] for k, n in run.counts.items()}


@dataclass
class Exported:
    """A note as Evernote gives it, from an export or from a connected account."""

    title: str
    content: str
    created_at: str | None
    updated_at: str | None
    tags: list[str] = field(default_factory=list)
    source_url: str | None = None
    # The names of attachments Evernote didn't hand over. Filled in while `files` is read.
    missing: list[str] = field(default_factory=list)


# The name, type and contents of each attachment, read one at a time.
Files = Iterable[tuple[str, str, bytes]]


def _import_note(note: etree._Element, title: str, notebook_id: str | None, run: Run) -> bool:
    created_at = _date(note.findtext("created"))
    exported = Exported(
        title=title, content=note.findtext("content") or "", created_at=created_at,
        updated_at=_date(note.findtext("updated")) or created_at,
        tags=[t.text.strip() for t in note.findall("tag") if t.text],
        source_url=note.findtext("note-attributes/source-url"),
    )
    return save(exported, _with_tasks(exported.content, note), _attachments(note, title), notebook_id, run, items.new_id())


def save(note: Exported, content: str, files: Files, notebook_id: str | None, run: Run, item_id: str) -> bool:
    """Save one note with its attachments, as `item_id`. `content` is its text with anything kept beside it put in.
    False when it was imported before."""
    ref = hashlib.sha1(f"{note.title}|{note.created_at}|{note.content[:2000]}".encode()).hexdigest()
    with connect() as c:
        if existing := c.execute("SELECT id FROM items WHERE source = 'evernote' AND source_ref = ?", (ref,)).fetchone():
            return run.already(c, existing["id"])
    stored: list[items.StoredFile] = []
    try:
        # Attachments are written before the transaction, so a large export doesn't hold the write lock while
        # files upload.
        media: dict[str, tuple[str, str, str]] = {}
        for name, mime, raw in files:
            stored.append(f := items.put_file(item_id, name, raw, mime))
            media[hashlib.md5(raw).hexdigest()] = (f.id, f.mime, name)
        body = _body(content, media, note.source_url)
        body += "".join(f"<p>[{html.escape(name)} didn’t come across from Evernote]</p>" for name in note.missing)
        with transaction() as c:
            items.create_item(
                c, kind="note", title=note.title, notebook_id=notebook_id, tags=note.tags, source="evernote",
                source_ref=ref, created_at=note.created_at, updated_at=note.updated_at, status="processing", item_id=item_id,
            )
            run.made(c, item_id)
            for f in stored:
                items.record_file(c, f)
            c.execute(
                "UPDATE items SET body_html = ?, body_text = ? WHERE id = ?",
                (body, items.html_to_text(body), item_id),
            )
            if media:
                items.enqueue(c, "process", item_id)
            else:
                c.execute("UPDATE items SET status = 'ready' WHERE id = ?", (item_id,))
            items.reindex(c, item_id)
    except Exception:
        for f in stored:
            f.discard()
        raise
    return True


def _attachments(note: etree._Element, title: str) -> Files:
    for i, res in enumerate(note.findall("resource")):
        data_b64 = res.findtext("data")
        if not data_b64:
            continue
        try:
            raw = base64.b64decode(data_b64)
        except ValueError:
            log.warning("skipped an unreadable attachment in %r", title)
            continue
        yield (res.findtext("resource-attributes/file-name") or f"attachment-{i + 1}",
               res.findtext("mime") or "application/octet-stream", raw)


def _body(content: str, media: dict[str, tuple[str, str, str]], source_url: str | None) -> str:
    source_link = f'<p><a href="{html.escape(source_url)}">{html.escape(source_url)}</a></p>' if source_url else ""
    body = _enml_to_html(content, media) + source_link
    if source_url and ("--en-clipped" in content or content.count("style=") >= 5):
        # A web clip: the article with its layout, without the rest of the page it was clipped from.
        body = reformat_evernote_clip(_enml_to_html(content, media, flatten=False) + source_link) or body
    return body
