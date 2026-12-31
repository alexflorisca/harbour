"""What each app's export needs before its notes read well: finding the notes in it, their dates, tags and notebooks,
and leaving out what is only the app's own bookkeeping. Each function here looks for one app's files and changes the
archive if they are there. Notion, which has databases, is in notion.py."""

import html
import json
import re
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import PurePosixPath

from .archive import Archive, Entry
from .notes import MARKDOWN, TEXT, Draft, markdown_note, text_html, unique, with_hashtags

# Obsidian's drawings and boards, which are layouts rather than notes.
OBSIDIAN_LEFT_OUT = {".canvas": "Obsidian canvas", ".base": "Obsidian base", ".excalidraw": "Excalidraw drawing"}
# Bear's tags may hold spaces when they are closed: #meal plan#.
BEAR_TAG = re.compile(r"(?<![\w#])#([^\W\d_][\w/ -]{0,60}\w)#(?![\w#])")
BUNDLE_TEXT = re.compile(r"^(.*?)([^/]+)\.textbundle/text\.(?:md|markdown|txt)$", re.IGNORECASE)
JOPLIN_FIELD = re.compile(r"^([a-z_]+): ?(.*)$")


def _json(data: bytes) -> dict:
    try:
        value = json.loads(data)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def harbour(a: Archive) -> None:
    """Harbour's own export: the bookkeeping at the top of its zip isn't anyone's note."""
    if (manifest := a.entries.get("manifest.json")) and "items" in (about := _json(_read(manifest))):
        a.entries.pop("manifest.json")
        # Tasks, the journal and so on aren't notes. The journal above all mustn't become any: notes can be searched.
        if folder := about.get("data_folder"):
            for path in [p for p in a.entries if p.startswith(f"{folder}/")]:
                a.drop(path)
            a.left_out["kinds of thing that aren’t notes, such as tasks"] += len(about.get("data") or [])
        a.entries.pop("Missing files.txt", None)
        a.loose.add("Unfiled")


def obsidian(a: Archive) -> None:
    for path in list(a.entries):
        for ending, why in OBSIDIAN_LEFT_OUT.items():
            if path.lower().endswith((ending, f"{ending}.md")):
                a.drop(path, why)


def bear(a: Archive) -> None:
    """TextBundles, which Bear (also its .bear2bk backup), Craft and Ulysses write: a folder for each note, with its
    text, its pictures and an info.json."""
    for path in list(a.entries):
        if not (m := BUNDLE_TEXT.match(path)):
            continue
        folder = path.rsplit("/", 1)[0]
        info = a.entries.pop(f"{folder}/info.json", None)
        about = _json(info.read()) if info else {}
        ours = about.get("net.shinyfrog.bear") or {}
        from_bear = "bear" in str(about.get("creatorIdentifier", "")).lower() or bool(ours)
        parent = m[1].strip("/").rsplit("/", 1)[-1]
        entry = a.entries[path]
        a.entries[path] = replace(entry, note=_bundle_reader(m[2], ours, "Bear" if from_bear else parent))


def _bundle_reader(name: str, about: dict, notebook: str) -> Callable[[bytes], Draft]:
    def read(data: bytes) -> Draft:
        text = data.decode("utf-8-sig", "replace")
        spaced = [m[1] for m in BEAR_TAG.finditer(text)]
        # Without the closing #, so its first word isn't taken for a tag as well.
        draft = markdown_note(name, text)
        words = {t.split()[0].lower() for t in spaced if " " in t}
        draft.tags = unique([*spaced, *(t for t in draft.tags if t.lower() not in words)])
        draft.notebook = notebook
        draft.created_at = _when(about.get("creationDate")) or draft.created_at
        draft.updated_at = _when(about.get("modificationDate")) or draft.updated_at or draft.created_at
        draft.trashed = bool(about.get("trashed"))
        return draft

    return read


def _when(value) -> str | None:
    """A date as apps write them in JSON: ISO text, or seconds or milliseconds since 1970."""
    try:
        if isinstance(value, str) and not value.isdigit():
            when = datetime.fromisoformat(value.replace("Z", "+00:00"))
            when = when if when.tzinfo else when.replace(tzinfo=UTC)
        elif value:
            seconds = float(value)
            when = datetime.fromtimestamp(seconds / 1000 if seconds > 1e11 else seconds, UTC)
        else:
            return None
        return when.astimezone(UTC).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def simplenote(a: Archive) -> None:
    """Simplenote's zip holds every note twice: as a text file, and in notes.json with its dates and tags."""
    for path in [p for p in a.entries if PurePosixPath(p).name == "notes.json"]:
        notes = _json(a.entries[path].read()).get("activeNotes")
        if not isinstance(notes, list):
            continue
        a.entries.clear()
        a.notebook = a.notebook or "Simplenote"
        for i, note in enumerate(n for n in notes if isinstance(n, dict)):
            data = json.dumps(note, sort_keys=True).encode()
            a.entries[f"{note.get('id') or i}.simplenote"] = Entry(lambda data=data: data, note=_simplenote)
        return


def _simplenote(data: bytes) -> Draft:
    note = json.loads(data)
    text = (note.get("content") or "").replace("\r\n", "\n").strip()
    # Its notes have no titles: the app shows the first line as one.
    first, _, rest = text.partition("\n")
    title = first.lstrip("#").strip()[:300]
    draft = markdown_note(title, rest, titled=True) if note.get("markdown") else Draft(title, text_html(rest), with_hashtags([], rest))
    draft.tags = unique([*map(str, note.get("tags") or []), *draft.tags])
    draft.created_at = _when(note.get("creationDate"))
    draft.updated_at = _when(note.get("lastModified")) or draft.created_at
    return draft


def keep(a: Archive) -> None:
    """Google Keep notes from Takeout: a .json for each, with an .html copy beside it."""
    found = [p for p in a.entries if p.lower().endswith(".json") and "/Keep/" in f"/{p}"]
    found = [p for p in found if keep_note(_read(a.entries[p])) is not None]
    for path in found:
        a.entries[path] = replace(a.entries[path], note=keep_note)
        a.drop(path[:-5] + ".html")
    if found:
        for path in [p for p in a.entries if p.endswith(("Keep/Labels.txt", "Takeout/archive_browser.html"))]:
            a.drop(path)


def _read(entry: Entry) -> bytes:
    """An entry's contents, or nothing if it is damaged: its own turn skips it and says so."""
    try:
        return entry.read()
    except Exception:
        return b""


def _usec(value) -> str | None:
    try:
        return datetime.fromtimestamp(int(value) / 1_000_000, UTC).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def keep_note(data: bytes) -> Draft | None:
    """A Google Keep note, or None if the file isn't one. Its checklist becomes a checklist, and its pictures and
    files point at their paths beside it."""
    if data.lstrip()[:1] != b"{":
        return None
    note = _json(data)
    if "userEditedTimestampUsec" not in note or not ("textContent" in note or "listContent" in note or "attachments" in note):
        return None
    if note.get("textContentHtml"):
        from ..clipper import clean_html

        body = clean_html(note["textContentHtml"])
    else:
        body = text_html(note.get("textContent") or "")
    if ticks := [i for i in note.get("listContent") or [] if isinstance(i, dict) and (i.get("text") or "").strip()]:
        body += '<ul data-type="taskList">' + "".join(
            f'<li data-type="taskItem" data-checked="{"true" if i.get("isChecked") else "false"}"><p>{html.escape(i["text"])}</p></li>'
            for i in ticks) + "</ul>"
    for f in note.get("attachments") or []:
        path = html.escape(f.get("filePath") or "", quote=True)
        if path and (f.get("mimetype") or "").startswith("image/"):
            body += f'<img src="{path}">'
        elif path:
            body += f'<p><a href="{path}">{path}</a></p>'
    for link in note.get("annotations") or []:
        url = link.get("url") or ""
        if url.startswith(("http://", "https://")):
            label = html.escape(link.get("title") or url)
            body += f'<p><a href="{html.escape(url, quote=True)}">{label}</a></p>'
    return Draft((note.get("title") or "").strip()[:300], body,
                 [lab["name"] for lab in note.get("labels") or [] if isinstance(lab, dict) and lab.get("name")],
                 _usec(note.get("createdTimestampUsec")), _usec(note["userEditedTimestampUsec"]),
                 trashed=bool(note.get("isTrashed")))


def _joplin_item(data: bytes) -> tuple[str, str, dict[str, str]]:
    """One of Joplin's files as (title, text, fields): its fields are the last lines, after a blank one."""
    lines = data.decode("utf-8-sig", "replace").replace("\r\n", "\n").rstrip("\n").split("\n")
    at = len(lines)
    fields: dict[str, str] = {}
    while at and (m := JOPLIN_FIELD.match(lines[at - 1])):
        fields.setdefault(m[1], m[2])
        at -= 1
    title, _, body = "\n".join(lines[:at]).strip("\n").partition("\n")
    return title.strip(), body.strip("\n"), fields


def joplin(a: Archive) -> None:
    """Joplin's own export (.jex): notes, notebooks, tags and files, each a file named by its id that says what it is."""
    items = {}
    for path in [p for p in a.entries if "/" not in p and p.endswith(".md")]:
        title, body, fields = _joplin_item(_read(a.entries[path]))
        if fields.get("type_") and fields.get("id", path[:-3]) == path[:-3]:
            items[path[:-3]] = (title, body, fields)
    if not items:
        return
    names = {i: title for i, (title, _, _) in items.items()}
    tagged: dict[str, list[str]] = {}
    paths: dict[str, str] = {}
    for item_id, (title, body, f) in items.items():
        entry = a.entries.pop(f"{item_id}.md")
        kind = f["type_"]
        if f.get("encryption_applied") == "1":
            if kind in ("1", "4"):
                a.left_out["encrypted in Joplin"] += 1
        elif kind == "6" and f.get("tag_id") in names:
            tagged.setdefault(f.get("note_id", ""), []).append(names[f["tag_id"]])
        elif kind == "4":
            ending = f".{f['file_extension']}" if f.get("file_extension") else ""
            path = next((p for p in (f"resources/{item_id}{ending}", f"resources/{item_id}") if p in a.entries), None)
            if path:
                paths[item_id] = path
                a.entries[path].filename = title or f.get("filename") or None
        elif kind == "1":
            paths[item_id] = f"{item_id}.md"
            a.entries[f"{item_id}.md"] = replace(entry, note=lambda _, i=item_id: _joplin_note(items[i], names, tagged.get(i, [])))
    a.lookups.append(lambda ref: paths.get(ref[2:34]) if ref.startswith(":/") else None)
    a.notebook = a.notebook or "Joplin"


def _joplin_note(item: tuple[str, str, dict[str, str]], names: dict[str, str], tags: list[str]) -> Draft:
    title, body, f = item
    if f.get("markup_language") == "2":
        from ..clipper import clean_html

        draft = Draft(title, clean_html(body))
    else:
        draft = markdown_note(title, body, titled=True)
    if (url := f.get("source_url", "")).startswith(("http://", "https://")):
        shown = html.escape(url, quote=True)
        draft.body_html += f'<p><a href="{shown}">{shown}</a></p>'
    draft.tags = unique([*tags, *draft.tags])
    draft.created_at = _when(f.get("user_created_time") or f.get("created_time"))
    draft.updated_at = _when(f.get("user_updated_time") or f.get("updated_time")) or draft.created_at
    draft.notebook = names.get(f.get("parent_id", ""))
    draft.trashed = f.get("deleted_time", "0") not in ("", "0")
    return draft


def is_note(path: str) -> bool:
    return path.lower().endswith(MARKDOWN + TEXT)


ARRANGE: list[Callable[[Archive], None]] = [harbour, obsidian, bear, simplenote, keep, joplin]
