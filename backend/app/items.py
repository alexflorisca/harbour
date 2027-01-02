"""Item, file, tag and notebook operations shared by the REST API, MCP server and importers."""

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime
from dataclasses import dataclass
import io
import json
import logging
import mimetypes
import re
import sqlite3
from pathlib import Path
from typing import Any, BinaryIO

from bs4 import BeautifulSoup, NavigableString

from . import shared_lists, tenant
from .db import after_commit, connect, new_id, now, placeholders, transaction, unpack_text
from .ordering import by_name
from .search.dates import date_words
from .search.vocabulary import update_words
from .search.words import pack_words, unpack_words
from .storage import get_storage

log = logging.getLogger(__name__)

AUDIO_EXT = {".mp3", ".m4a", ".wav", ".ogg", ".oga", ".opus", ".webm", ".flac", ".aac", ".mp4", ".mov"}


class NotFound(Exception):
    """Raised with the id that matched nothing. Its message is what an agent using the MCP tools sees."""

    def __str__(self) -> str:
        return (f"Nothing in Harbour has the id {self.args[0]!r}. It may have been deleted; search or list again "
                "for the current id.") if self.args else "Not found in Harbour."


class Conflict(Exception):
    """A note's body changed since the copy an edit was based on."""


def body_version(body_html: str) -> str:
    """Identifies a body, so a save can say which copy it edited."""
    return hashlib.sha256(body_html.encode()).hexdigest()[:16]


BLOCK_TAGS = ["p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "tr", "br", "hr", "td", "th"]


def _previews() -> dict:
    """List previews by tag, for notes laid out from a template: receipts here, others from modules."""
    from . import modules
    from .receipts import preview

    return {"receipt": preview, **modules.previews()}


def list_preview(text: str, tags, shapes: dict | None = None) -> str:
    """The text a note list shows under an item's title, from its body (or read text) and tags."""
    if not text:
        return text
    text = text[:600]
    # Attachment lines ("📎 scan0042.pdf") say nothing the file icon doesn't.
    text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("📎"))
    shapes = _previews() if shapes is None else shapes
    shape = next((shapes[t] for t in tags if t in shapes), None)
    if shape:
        text = shape(text)
    return text.strip()[:240]


def html_to_text(html: str) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, "lxml")
    # Break lines only at block boundaries so inline formatting doesn't split words onto separate lines. A table
    # row stays on one line, though the editor puts a paragraph in every cell.
    # The line breaks between a table's tags in imported HTML aren't text either.
    for part in soup.find_all(["table", "thead", "tbody", "tfoot", "tr"]):
        for child in list(part.children):
            if isinstance(child, NavigableString) and not child.strip():
                child.extract()
    in_cells: set[int] = set()
    for el in soup.find_all(True):  # parents first, so each only has to look at its own
        if el.parent.name in ("td", "th") or id(el.parent) in in_cells:
            in_cells.add(id(el))
    for el in soup.find_all(BLOCK_TAGS):
        el.append(" " if el.name in ("td", "th") or id(el) in in_cells else "\n")
    text = re.sub(r"[ \t]+", " ", soup.get_text())
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()


def guess_mime(filename: str, given: str | None = None) -> str:
    if given and given != "application/octet-stream":
        return given
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


def kind_for(filename: str, mime: str) -> str:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if mime.startswith("audio/") or (ext in AUDIO_EXT and not mime.startswith("image/")):
        return "audio"
    return "document"


def title_from_filename(filename: str) -> str:
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    return re.sub(r"[_\-]+", " ", stem).strip() or filename


# ---------- tags & notebooks ----------


def _ensure_tag(c: sqlite3.Connection, name: str) -> str:
    name = name.strip().lstrip("#")
    row = c.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    tag_id = new_id()
    c.execute("INSERT INTO tags (id, name) VALUES (?, ?)", (tag_id, name))
    return tag_id


def ensure_notebook(c: sqlite3.Connection, name: str) -> str:
    name = name.strip()
    if not name:
        raise ValueError("a notebook needs a name")
    row = c.execute("SELECT id FROM notebooks WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    nb_id = new_id()
    c.execute("INSERT INTO notebooks (id, name, created_at) VALUES (?, ?, ?)", (nb_id, name, now()))
    from . import notebook_covers

    notebook_covers.queue(c)
    return nb_id


def drop_notebook(c: sqlite3.Connection, nb_id: str) -> str | None:
    """Delete a notebook, leaving what is in it in none. Returns the storage key of its cover photo, if it has one, to
    delete once this is saved."""
    from . import notebook_covers

    cover = notebook_covers.forget(c, nb_id)
    c.execute("DELETE FROM notebooks WHERE id = ?", (nb_id,))
    return cover


def list_notebooks() -> list[dict]:
    with connect() as c:
        rows = c.execute(
            """SELECT n.id, n.name, n.created_at, n.cover_at, n.cover_credit, n.cover_drawing,
                      (SELECT MAX(i.updated_at) FROM items i WHERE i.notebook_id = n.id AND i.trashed_at IS NULL)
                        AS updated_at,
                      (SELECT COUNT(*) FROM items i WHERE i.notebook_id = n.id AND i.trashed_at IS NULL) AS count
               FROM notebooks n"""
        ).fetchall()
        choosing = c.execute("SELECT 1 FROM jobs WHERE type = 'notebook_cover' AND status IN ('pending', 'running')").fetchone()
    from . import notebook_covers

    notebooks = []
    for r in rows:
        nb = dict(r)
        at, chosen = nb.pop("cover_at"), nb.pop("cover_drawing")
        nb["drawing"] = notebook_covers.drawing(nb["name"], chosen)
        # The AI is still choosing its drawing: the page asks again until it has.
        nb["cover_pending"] = bool(choosing) and not at and not chosen
        # The address changes with the photo, so browsers can keep it.
        nb["cover"] = f"/api/notebooks/{nb['id']}/cover?v={at}" if at else None
        notebooks.append(nb)
    return sorted(notebooks, key=lambda n: by_name(n["name"]))


def list_tags() -> list[dict]:
    """The person's own tags, and those Harbour has given any note. One in both is listed once, with all its items."""
    with connect() as c:
        rows = c.execute(
            """WITH tagged AS (
                 SELECT t.name, it.item_id FROM tags t LEFT JOIN item_tags it ON it.tag_id = t.id
                 UNION ALL
                 SELECT a.name, x.item_id FROM auto_tags a JOIN item_auto_tags x ON x.tag_id = a.id AND x.removed = 0)
               SELECT coalesce(t.id, a.id) AS id, coalesce(t.name, a.name) AS name, COUNT(DISTINCT i.id) AS count
               FROM tagged
               LEFT JOIN tags t ON t.name = tagged.name
               LEFT JOIN auto_tags a ON a.name = tagged.name
               LEFT JOIN items i ON i.id = tagged.item_id AND i.trashed_at IS NULL
               GROUP BY tagged.name COLLATE NOCASE"""
        ).fetchall()
        return sorted((dict(r) for r in rows), key=lambda t: by_name(t["name"]))


def set_tags(c: sqlite3.Connection, item_id: str, names: list[str], replace: bool = True) -> None:
    if replace:
        c.execute("DELETE FROM item_tags WHERE item_id = ?", (item_id,))
    for name in {n.strip().lstrip("#") for n in names if n.strip().lstrip("#")}:
        tag_id = _ensure_tag(c, name)
        c.execute("INSERT OR IGNORE INTO item_tags (item_id, tag_id) VALUES (?, ?)", (item_id, tag_id))


def item_tags(c: sqlite3.Connection, item_id: str) -> list[str]:
    rows = c.execute(
        "SELECT t.name FROM tags t JOIN item_tags it ON it.tag_id = t.id WHERE it.item_id = ? ORDER BY t.name",
        (item_id,),
    ).fetchall()
    return [r["name"] for r in rows]


# ---------- indexing ----------


def reindex(c: sqlite3.Connection, item_id: str) -> None:
    """Refresh an item's keyword index entry and queue its embeddings for meaning-based search."""
    from . import embeddings

    indexed = index_keywords(c, item_id)
    after_commit(c, lambda: embeddings.refresh_item(item_id))
    if not indexed:
        return
    source = indexed[1]
    if embeddings.semantic_available():
        # Only edits wait: a new note becomes findable by meaning straight away.
        editing = c.execute("SELECT 1 FROM items i WHERE id = ? AND kind = 'note' AND EXISTS "
                            "(SELECT 1 FROM chunks WHERE item_id = i.id)", (item_id,)).fetchone()
        queue_embed(c, item_id, priority=-1 if source in ("drive", "gmail") else PRIORITY_SOON,
                    delay=EDIT_EMBED_DELAY_SECONDS if editing else 0)
    if source not in ("drive", "gmail"):
        from . import entities

        kind = c.execute("SELECT kind FROM items WHERE id = ?", (item_id,)).fetchone()
        entities.queue(c, item_id, source, kind["kind"] if kind else None)
        from . import auto_tags

        auto_tags.changed(c)


def keyword_columns(c: sqlite3.Connection, item_id: str) -> tuple[int, list[str | None], str] | None:
    """An item's rowid, the text of each keyword index column, and its source; None for a missing or trashed
    item."""
    row = c.execute(
        """SELECT i.rowid, i.title, i.body_text, untext(i.extracted_text) AS extracted_text, i.summary, i.trashed_at, i.source,
                  i.created_at, n.name AS notebook
           FROM items i LEFT JOIN notebooks n ON n.id = i.notebook_id WHERE i.id = ?""", (item_id,)
    ).fetchone()
    if not row or row["trashed_at"]:
        return None
    filenames = " ".join(r["filename"] for r in c.execute(
        "SELECT filename FROM files WHERE item_id = ? AND role = 'original'", (item_id,)))
    # The notebook name and attachment names are searchable too, weighted like tags and body text.
    dates = date_words(row["title"], row["body_text"] or row["extracted_text"] or "")
    labels = " ".join([*item_tags(c, item_id), row["notebook"] or "", dates]).strip()
    extracted = f"{filenames}\n{row['extracted_text']}".strip() if filenames and row["source"] != "drive" else row["extracted_text"]
    return row["rowid"], [row["title"], row["body_text"], extracted, row["summary"], labels], row["source"]


def index_keywords(c: sqlite3.Connection, item_id: str) -> tuple[str, str] | None:
    """Rewrite an item's keyword index row. Returns the indexed text and the item's source, or None for a
    missing or trashed item."""
    old = drop_keywords(c, item_id)
    found = keyword_columns(c, item_id)
    if not found:
        update_words(c, old, "")
        return None
    rowid, columns, source = found
    c.execute(
        "INSERT INTO items_fts (rowid, item_id, title, body, extracted, summary, tags) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (rowid, item_id, *columns),
    )
    text = " ".join(t or "" for t in columns)
    c.execute("INSERT OR REPLACE INTO item_words (item_id, words) VALUES (?, ?)", (item_id, pack_words(text)))
    update_words(c, old, text)
    return text, source


def unindex(c: sqlite3.Connection, item_id: str) -> None:
    """Take an item out of keyword search, meaning search and the spelling vocabulary, for an item being deleted."""
    from . import embeddings

    update_words(c, drop_keywords(c, item_id), "")
    after_commit(c, lambda: embeddings.refresh_item(item_id))


def drop_keywords(c: sqlite3.Connection, item_id: str) -> str:
    """Remove an item's keyword index row. Returns its text, so the caller can move the vocabulary on;
    callers that don't re-add the item must pass it to update_words with empty new text."""
    rowid = c.execute("SELECT rowid FROM items WHERE id = ?", (item_id,)).fetchone()
    old = c.execute("SELECT words FROM item_words WHERE item_id = ?", (item_id,)).fetchone()
    c.execute("DELETE FROM item_words WHERE item_id = ?", (item_id,))
    if rowid:
        c.execute("DELETE FROM items_fts WHERE rowid = ?", (rowid[0],))
    return unpack_words(old[0]) if old else ""


# A note being typed saves every pause; embedding it each time would rerun the model over the whole note while
# the person is still writing.
EDIT_EMBED_DELAY_SECONDS = 30


def queue_embed(c: sqlite3.Connection, item_id: str, priority: int = 0, delay: int = 0) -> None:
    if not c.execute(
        "SELECT 1 FROM jobs WHERE type = 'embed' AND item_id = ? AND status = 'pending'", (item_id,)
    ).fetchone():
        enqueue(c, "embed", item_id, priority=priority)
    if delay:
        c.execute(
            "UPDATE jobs SET run_after = strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now', ?) "
            "WHERE type = 'embed' AND item_id = ? AND status = 'pending'", (f"+{delay} seconds", item_id))


# ---------- jobs ----------


# Text extraction makes a new item searchable, so it goes ahead of everything else; its meaning vectors
# and title come next; layout and organising can wait.
PRIORITY_EXTRACT = 10
PRIORITY_SOON = 5


def enqueue(
    c: sqlite3.Connection, job_type: str, item_id: str | None = None, payload: dict | None = None, priority: int = 0,
) -> None:
    """Queue a job. Negative priority is background work that runs only when nothing else is waiting. A job queued
    while another Google account is in effect runs with that account in effect too."""
    from .importers.gdrive import current

    if current() and "account" not in (payload or {}):
        payload = {**(payload or {}), "account": current()}
    ts = now()
    c.execute(
        "INSERT INTO jobs (type, item_id, payload, priority, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        (job_type, item_id, json.dumps(payload or {}), priority, ts, ts),
    )


# ---------- items ----------

# What Google keeps, listed here so it can be found.
SYNCED = ("drive", "gmail")


def create_item(
    c: sqlite3.Connection,
    *,
    kind: str,
    title: str = "",
    title_is_auto: bool = False,
    body_html: str = "",
    notebook_id: str | None = None,
    tags: list[str] | None = None,
    source: str = "manual",
    source_ref: str | None = None,
    status: str = "ready",
    created_at: str | None = None,
    updated_at: str | None = None,
    item_id: str | None = None,
) -> str:
    from . import portable

    expected = source in SYNCED and source_ref and portable.expected(c, source, source_ref)
    item_id = item_id or expected or new_id()
    ts = now()
    c.execute(
        """INSERT INTO items (id, kind, title, title_is_auto, body_html, body_text, notebook_id, source, source_ref,
                              status, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            item_id, kind, title, int(title_is_auto), body_html, html_to_text(body_html), notebook_id,
            source, source_ref, status, created_at or ts, updated_at or created_at or ts,
        ),
    )
    if tags:
        set_tags(c, item_id, tags)
    if body_html:
        update_links(c, item_id, body_html)
    if expected and expected == item_id:
        portable.arrived(c, item_id)
    reindex(c, item_id)
    return item_id


@dataclass(frozen=True)
class StoredFile:
    """A file written to storage and not yet recorded in the database."""

    id: str
    item_id: str
    key: str
    filename: str
    mime: str
    size: int
    sha256: str

    def discard(self) -> None:
        try:
            get_storage().delete(self.key)
        except Exception:
            log.exception("couldn't remove the unrecorded file %s", self.key)


class _Hashing:
    """A file read through once, noting its size and SHA-256 as it goes, so a large upload is stored without being
    held in memory."""

    def __init__(self, f: BinaryIO) -> None:
        self.f, self.size, self.hash = f, 0, hashlib.sha256()

    def read(self, n: int = -1) -> bytes:
        chunk = self.f.read(n)
        self.size += len(chunk)
        self.hash.update(chunk)
        return chunk


def put_file(item_id: str, filename: str, data: BinaryIO | bytes, mime: str | None = None) -> StoredFile:
    """Write a file to storage. Done before the transaction that records it, so a large or slow upload doesn't
    hold the write lock; discard() it if that transaction fails."""
    reader = _Hashing(io.BytesIO(data) if isinstance(data, bytes) else data)
    mime = guess_mime(filename, mime)
    file_id = new_id()
    key = f"{item_id[:2]}/{item_id}/{file_id}"
    get_storage().put(key, reader, mime)
    return StoredFile(file_id, item_id, key, filename, mime, reader.size, reader.hash.hexdigest())


def record_file(c: sqlite3.Connection, f: StoredFile, role: str = "original") -> str:
    c.execute(
        """INSERT INTO files (id, item_id, role, storage_key, filename, mime, size, sha256, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (f.id, f.item_id, role, f.key, f.filename, f.mime, f.size, f.sha256, now()),
    )
    return f.id


def store_file(
    c: sqlite3.Connection, item_id: str, filename: str, data: BinaryIO | bytes, mime: str | None = None,
    role: str = "original",
) -> str:
    return record_file(c, put_file(item_id, filename, data, mime), role)


def ingest_file(
    filename: str, data: bytes | BinaryIO, mime: str | None = None, *, title: str = "", notebook_id: str | None = None,
    tags: list[str] | None = None, source: str = "upload", source_ref: str | None = None,
    created_at: str | None = None, made: Callable[[sqlite3.Connection, str], None] | None = None,
) -> str | None:
    """Create a document or audio item for one file and queue it for processing. `made` is told of it as it is saved.

    Returns None when an item with the same source_ref already exists.
    """
    mime = guess_mime(filename, mime)
    item_id = new_id()
    stored = put_file(item_id, filename, data, mime)
    recorded = False
    try:
        with transaction() as c:
            if source_ref and c.execute(
                "SELECT 1 FROM items WHERE source = ? AND source_ref = ?", (source, source_ref)
            ).fetchone():
                return None
            create_item(
                c, kind=kind_for(filename, mime), title=title or title_from_filename(filename), title_is_auto=not title,
                notebook_id=notebook_id, tags=tags, source=source, source_ref=source_ref, status="processing",
                created_at=created_at, item_id=item_id,
            )
            record_file(c, stored)
            reindex(c, item_id)
            enqueue(c, "process", item_id, priority=PRIORITY_EXTRACT)
            if made:
                made(c, item_id)
        recorded = True
    finally:
        if not recorded:
            stored.discard()
    return item_id


def is_media(mime: str, filename: str) -> bool:
    return mime.startswith(("audio/", "video/")) or filename.lower().endswith(
        (".m4a", ".mp3", ".wav", ".webm", ".ogg", ".opus", ".flac"))


def _file_dict(r: sqlite3.Row) -> dict:
    d = {
        "id": r["id"], "filename": r["filename"], "mime": r["mime"], "size": r["size"], "role": r["role"],
        "url": f"/api/files/{r['id']}/content", "processed": bool(r["processed"]),
    }
    # Each recording shows its own transcript; a document's text stays in the item's combined text, which can be long.
    if r["role"] == "original" and is_media(r["mime"], r["filename"]):
        d["text"] = r["text"]
    return d


def get_item(item_id: str) -> dict:
    with connect() as c:
        row = c.execute(
            "SELECT i.*, n.name AS notebook_name FROM items i LEFT JOIN notebooks n ON n.id = i.notebook_id WHERE i.id = ?",
            (item_id,),
        ).fetchone()
        if not row:
            raise NotFound(item_id)
        files = c.execute("SELECT * FROM files WHERE item_id = ? ORDER BY created_at", (item_id,)).fetchall()
        item = dict(row)
        item["extracted_text"] = unpack_text(item["extracted_text"])
        item["pinned"] = bool(item["pinned"])
        item["title_is_auto"] = bool(item["title_is_auto"])
        item["organised"] = bool(item["organised"])
        item["body_version"] = body_version(item["body_html"])
        item["tags"] = item_tags(c, item_id)
        from .auto_tags import of_item

        item["auto_tags"] = of_item(c, item_id)
        # The same preview the lists show, so a list row can be brought up to date from a save's response.
        item["preview"] = list_preview(item["body_text"] or item["extracted_text"] or "", item["tags"])
        from . import receipts

        item["receipt"] = receipts.slip(item["body_html"] or "") if receipts.TAG in item["tags"] else None
        item["files"] = [_file_dict(f) for f in files]
        item["drive"] = _drive_dict(c, item_id) if item["source"] == "drive" else None
        item["email"] = _email_dict(c, item_id, item["extracted_text"] or "") if item["source"] == "gmail" else None
        from .reminders import for_item

        item["reminders"] = for_item(c, item_id)
        item["backlinks"] = backlinks(c, item_id)
        return item


def _email_dict(c: sqlite3.Connection, item_id: str, text: str) -> dict | None:
    from .email_text import tidy_text
    from .gmail_attachments import for_message

    row = c.execute("SELECT id, thread_id, sender, body_chars, account FROM gmail_messages WHERE item_id = ?",
                    (item_id,)).fetchone()
    if not row:
        return None
    return {"link": web_link(row["thread_id"], row["account"]), "from": row["sender"], "message_id": row["id"],
            "attachments": for_message(c, row["id"]), "body_chars": row["body_chars"],
            "body": tidy_text(text[:row["body_chars"]])}


def _drive_dict(c: sqlite3.Connection, item_id: str) -> dict | None:
    from .drive_index import drive_info, folder_path
    from .importers.gdrive import can_edit

    row = c.execute("SELECT * FROM drive_files WHERE item_id = ?", (item_id,)).fetchone()
    if not row:
        return None
    return {**drive_info(row), "path": folder_path(c, row["parent_id"]), "can_edit": can_edit(row["account"])}


REVISION_GAP_SECONDS = 600
MAX_REVISIONS = 100


def save_revision(c: sqlite3.Connection, item_id: str, force: bool = False) -> None:
    """Keep the item's current title and body as a revision before they change.

    Autosave sends many small edits, so a new revision starts only after a pause of REVISION_GAP_SECONDS
    since the last one, unless forced (restores and automatic changes)."""
    from datetime import UTC, datetime

    row = c.execute("SELECT title, body_html, updated_at FROM items WHERE id = ?", (item_id,)).fetchone()
    if not row or not (row["title"] or row["body_html"]):
        return
    last = c.execute(
        "SELECT title, body_html, created_at FROM revisions WHERE item_id = ? ORDER BY id DESC LIMIT 1", (item_id,)
    ).fetchone()
    if last and last["title"] == row["title"] and last["body_html"] == row["body_html"]:
        return
    if last and not force:
        age = (datetime.now(UTC) - datetime.fromisoformat(last["created_at"])).total_seconds()
        if age < REVISION_GAP_SECONDS:
            return
    c.execute(
        "INSERT INTO revisions (item_id, title, body_html, created_at) VALUES (?, ?, ?, ?)",
        (item_id, row["title"], row["body_html"], now()),
    )
    c.execute(
        "DELETE FROM revisions WHERE item_id = ? AND id NOT IN "
        "(SELECT id FROM revisions WHERE item_id = ? ORDER BY id DESC LIMIT ?)",
        (item_id, item_id, MAX_REVISIONS),
    )


def list_revisions(item_id: str) -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT id, title, body_html, created_at FROM revisions WHERE item_id = ? ORDER BY id DESC", (item_id,)
        ).fetchall()
    return [{"id": r["id"], "title": r["title"], "created_at": r["created_at"],
             "preview": html_to_text(r["body_html"])[:300]} for r in rows]


def get_revision(item_id: str, revision_id: int) -> dict:
    with connect() as c:
        r = c.execute("SELECT * FROM revisions WHERE item_id = ? AND id = ?", (item_id, revision_id)).fetchone()
    if not r:
        raise NotFound(revision_id)
    return {"id": r["id"], "title": r["title"], "body_html": r["body_html"], "body_text": html_to_text(r["body_html"]),
            "created_at": r["created_at"]}


def restore_revision(item_id: str, revision_id: int) -> dict:
    rev = get_revision(item_id, revision_id)
    with transaction() as c:
        save_revision(c, item_id, force=True)
    return update_item(item_id, {"title": rev["title"], "body_html": rev["body_html"]}, revision=False)


ITEM_LINK_RE = re.compile(r'href="[^"]*[?&]item=([0-9a-f]{32})')


def update_links(c: sqlite3.Connection, item_id: str, body_html: str) -> None:
    """Record which items a note links to (links look like /?item=<id>), so each target can list its backlinks."""
    from . import renames

    renames.in_note(c, item_id, body_html)
    targets = set(ITEM_LINK_RE.findall(body_html or "")) - {item_id}
    c.execute("DELETE FROM links WHERE src = ?", (item_id,))
    for dst in targets:
        if c.execute("SELECT 1 FROM items WHERE id = ?", (dst,)).fetchone():
            c.execute("INSERT OR IGNORE INTO links (src, dst) VALUES (?, ?)", (item_id, dst))


def backlinks(c: sqlite3.Connection, item_id: str) -> list[dict]:
    rows = c.execute(
        """SELECT i.id, i.title, i.kind, i.source FROM links l JOIN items i ON i.id = l.src
           WHERE l.dst = ? AND i.trashed_at IS NULL ORDER BY i.updated_at DESC""", (item_id,)
    ).fetchall()
    return [dict(r) for r in rows]


# The columns of an item a person can set directly.
EDITABLE = {"title", "body_html", "notebook_id", "pinned", "summary", "icon"}


def _differing(current: sqlite3.Row, changes: dict[str, Any]) -> dict[str, Any]:
    """Only the changes that differ from the item as it is: a save sent again (its response lost) or a pin that is
    already set changes nothing, so the item keeps its place in the list and isn't indexed again. An automatic
    title typed as it is still counts: it becomes the person's own."""
    return {k: v for k, v in changes.items()
            if k not in EDITABLE or (int(v) if k == "pinned" else v) != current[k]
            or (k == "title" and current["title_is_auto"])}


def _loses_most(old_html: str, new_html: str) -> bool:
    old = html_to_text(old_html)
    return len(old) > 200 and len(html_to_text(new_html)) < len(old) / 2


def update_item(item_id: str, changes: dict[str, Any], revision: bool = True, base_version: str | None = None) -> dict:
    """With `base_version`, a new body is refused with `Conflict` if the body has changed since that version."""
    from . import renames

    with transaction() as c:
        current = c.execute("SELECT title, title_is_auto, body_html, notebook_id, pinned, summary, icon FROM items WHERE id = ?",
                            (item_id,)).fetchone()
        if not current:
            raise NotFound(item_id)
        if "body_html" in changes:
            changes = {**changes, "body_html": renames.names_now(c, changes["body_html"])}
        changes = _differing(current, changes)
        # A retry of a save that landed but whose response was lost sends the same body again: not a conflict.
        if (base_version and "body_html" in changes and changes["body_html"] != current["body_html"]
                and body_version(current["body_html"]) != base_version
                and not renames.same_but_for_names(c, item_id, base_version)):
            raise Conflict(item_id)
        content_changes = (("title" in changes and changes["title"] != current["title"])
                           or ("body_html" in changes and changes["body_html"] != current["body_html"]))
        if revision and content_changes:
            # Versions are usually kept some minutes apart, but not when most of the text is about to go.
            save_revision(c, item_id, force="body_html" in changes and _loses_most(current["body_html"], changes["body_html"]))
        sets, params = [], []
        for key, value in changes.items():
            if key in EDITABLE:
                sets.append(f"{key} = ?")
                params.append(int(value) if key == "pinned" else value)
        if "title" in changes:
            sets.append("title_is_auto = 0")
        if "body_html" in changes:
            sets.append("body_text = ?")
            params.append(html_to_text(changes["body_html"]))
            update_links(c, item_id, changes["body_html"])
            c.execute("DELETE FROM renamed_bodies WHERE item_id = ?", (item_id,))
        if content_changes:
            sets.append("edited_at = ?")
            params.append(datetime.now(UTC).isoformat(timespec="microseconds"))
        if sets:
            sets.append("updated_at = ?")
            params.append(now())
            c.execute(f"UPDATE items SET {', '.join(sets)} WHERE id = ?", (*params, item_id))
        tagged = "tags" in changes and changes["tags"] is not None
        if tagged:
            set_tags(c, item_id, changes["tags"])
        # Pinning changes nothing that is searched.
        if tagged or any(k in changes for k in ("title", "body_html", "notebook_id", "summary")):
            reindex(c, item_id)
    if "title" in changes:
        renames.follow()
    return get_item(item_id)


def append(item_id: str, added_to: Callable[[str], str]) -> dict:
    """Add to a note: `added_to` is given its body and returns it with the new part. The body as it was is kept as a
    version. An edit made in between (another append, the app) isn't overwritten."""
    for _ in range(5):
        item = get_item(item_id)
        if item["kind"] != "note":
            raise ValueError("only notes can be appended to")
        with transaction() as c:
            save_revision(c, item_id, force=True)
        try:
            return update_item(item_id, {"body_html": added_to(item["body_html"])}, revision=False,
                               base_version=item["body_version"])
        except Conflict:
            continue
    raise RuntimeError("the note kept changing; try again")


def title_of(item_id: str) -> str | None:
    with connect() as c:
        row = c.execute("SELECT title FROM items WHERE id = ?", (item_id,)).fetchone()
    return row["title"] if row else None


def recently_edited(limit: int = 5) -> list[dict]:
    """The items whose title or text was changed most recently."""
    with connect() as c:
        rows = c.execute("""SELECT id, title, kind, source FROM items WHERE edited_at IS NOT NULL AND trashed_at IS NULL
                            ORDER BY edited_at DESC LIMIT ?""", (limit,)).fetchall()
    return [dict(r) for r in rows]


def trash_item(item_id: str) -> None:
    with transaction() as c:
        c.execute("UPDATE items SET trashed_at = ? WHERE id = ?", (now(), item_id))
        reindex(c, item_id)


def restore_item(item_id: str) -> None:
    with transaction() as c:
        c.execute("UPDATE items SET trashed_at = NULL WHERE id = ?", (item_id,))
        reindex(c, item_id)


class NotInTrash(Exception):
    """Only what is in the trash can be deleted for good."""


def _in_trash(c: sqlite3.Connection, item_id: str) -> bool:
    row = c.execute("SELECT trashed_at FROM items WHERE id = ?", (item_id,)).fetchone()
    if row and not row["trashed_at"]:
        raise NotInTrash(item_id)
    return bool(row)


def delete_item(item_id: str, allowed: Callable[[sqlite3.Connection, str], bool] = _in_trash) -> bool:
    """Deletes an item for good if it is `allowed`, which is asked as it is deleted: it may have been restored or
    written in since whoever asked last saw it. Returns whether it was deleted."""
    storage = get_storage()
    with transaction() as c:
        if not allowed(c, item_id):
            return False
        stored = c.execute("SELECT id, storage_key FROM files WHERE item_id = ?", (item_id,)).fetchall()
        unindex(c, item_id)
        c.execute("DELETE FROM items WHERE id = ?", (item_id,))
    from . import embeddings

    embeddings.refresh_item(item_id)
    # The item is already gone; storage that can't be reached only leaves a stray file behind, not an error.
    for f in stored:
        try:
            storage.delete(f["storage_key"])
            thumb_path(f["id"]).unlink(missing_ok=True)
        except Exception:
            log.exception("couldn't delete the stored file %s", f["storage_key"])
    return True


# What in a note's HTML is content even with no text: pictures, recordings, embeds, rules and tables.
_CONTENT_TAGS = re.compile(r"<(img|video|audio|iframe|embed|object|hr|table)\b", re.I)


def _nothing_written(c: sqlite3.Connection, item_id: str, title: str, text: str) -> bool:
    """Whether a note has no title or text of its own. One laid out from a template is previewed without its empty
    layout, so a blank one previews as nothing, and is called "New" and its tag until it's given a name."""
    if not title and not text.strip():
        return True
    tags = [r["name"] for r in c.execute(
        "SELECT t.name FROM item_tags it JOIN tags t ON t.id = it.tag_id WHERE it.item_id = ?", (item_id,))]
    return any(title in ("", f"New {tag}") and not shape(text).strip()
               for tag, shape in _previews().items() if tag in tags)


def discard_if_empty(item_id: str) -> bool:
    """Deletes a note the person left with nothing in it, such as one made with New note and then left.

    Only a note written here counts: no title, text, picture, file, reminder, task, icon or pin, and no use in a
    module such as a planned meal. A notebook or tags it was made with don't count, as those come from where it was
    made, and nor do the headings, empty fields and name a new recipe or receipt starts with. Returns whether it was
    deleted."""
    return delete_item(item_id, _is_empty)


def discard_left_empty(before: datetime) -> int:
    """Deletes empty notes made and last touched before then. The app does this as one is left, unless it was closed
    first: a note begun from a phone's widget and thought better of. Returns how many."""
    until = before.isoformat(timespec="seconds")
    with connect() as c:
        ids = [r["id"] for r in c.execute(
            "SELECT id FROM items WHERE trashed_at IS NULL AND kind = 'note' AND source = 'manual' AND length(body_text) < 500 "
            "AND created_at < ? AND updated_at < ?", (until, until)).fetchall() if _is_empty(c, r["id"])]
    return sum(discard_if_empty(i) for i in ids)


def _is_empty(c: sqlite3.Connection, item_id: str) -> bool:
    from . import modules

    r = c.execute(
        """SELECT kind, source, title, body_html, body_text, extracted_text, summary, pinned, icon, trashed_at
           FROM items WHERE id = ?""", (item_id,)).fetchone()
    if (not r or r["kind"] != "note" or r["source"] != "manual" or r["trashed_at"] or r["pinned"] or r["icon"]
            or not _nothing_written(c, item_id, r["title"].strip(), r["body_text"])
            or r["extracted_text"].strip()
            or r["summary"].strip() or _CONTENT_TAGS.search(r["body_html"])):
        return False
    return not any(c.execute(f"SELECT 1 FROM {table} WHERE item_id = ? LIMIT 1", (item_id,)).fetchone()
                   for table in ("files", "reminders", "tasks", *modules.item_tables()))


def remove_file(file_id: str) -> str:
    """Takes one attached file off its item, with the searchable copy made from it. Returns the item's id."""
    storage = get_storage()
    with transaction() as c:
        f = c.execute("SELECT * FROM files WHERE id = ? AND role = 'original'", (file_id,)).fetchone()
        if not f:
            raise NotFound(file_id)
        item_id = f["item_id"]
        gone = [f]
        same_name = c.execute("SELECT COUNT(*) FROM files WHERE item_id = ? AND role = 'original' AND filename = ?",
                              (item_id, f["filename"])).fetchone()[0]
        if same_name == 1:
            gone += c.execute("SELECT * FROM files WHERE item_id = ? AND role = 'searchable' AND filename = ?",
                              (item_id, f["filename"])).fetchall()
        c.executemany("DELETE FROM files WHERE id = ?", [(g["id"],) for g in gone])
        left = c.execute("SELECT text, markdown FROM files WHERE item_id = ? AND role = 'original' ORDER BY created_at",
                         (item_id,)).fetchall()
        c.execute("UPDATE items SET extracted_text = packtext(?), extracted_markdown = ?, updated_at = ? WHERE id = ?", (
            "\n\n".join(r["text"] for r in left if r["text"]),
            "\n\n---\n\n".join(r["markdown"] for r in left if r["markdown"]), now(), item_id))
        reindex(c, item_id)
    for g in gone:
        try:
            storage.delete(g["storage_key"])
            thumb_path(g["id"]).unlink(missing_ok=True)
        except Exception:
            log.exception("couldn't delete the stored file %s", g["storage_key"])
    return item_id


def thumb_path(file_id: str) -> Path:
    return tenant.data_dir() / "thumbs" / f"{file_id}.jpg"


def _delete_if_trashed(item_id: str) -> bool:
    try:
        return delete_item(item_id)
    except NotInTrash:
        return False


def empty_trash() -> None:
    with connect() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM items WHERE trashed_at IS NOT NULL")]
    for item_id in ids:
        # One restored since the list was made stays.
        _delete_if_trashed(item_id)


BULK_ACTIONS = ("trash", "restore", "delete", "pin", "unpin", "move", "tag", "untag")


def bulk(ids: list[str], action: str, notebook_id: str | None = None, tag: str | None = None) -> int:
    """Apply one action to many items at once. Returns how many items it touched."""
    if action not in BULK_ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    if action in ("tag", "untag") and not (tag or "").strip():
        raise ValueError("a tag is needed")
    if action == "delete":
        return sum(_delete_if_trashed(item_id) for item_id in ids)
    with transaction() as c:
        ids = [r["id"] for r in c.execute(f"SELECT id FROM items WHERE id IN ({placeholders(ids)})", ids)]
        for item_id in ids:
            if action == "trash":
                c.execute("UPDATE items SET trashed_at = ? WHERE id = ?", (now(), item_id))
            elif action == "restore":
                c.execute("UPDATE items SET trashed_at = NULL WHERE id = ?", (item_id,))
            elif action in ("pin", "unpin"):
                c.execute("UPDATE items SET pinned = ? WHERE id = ?", (int(action == "pin"), item_id))
                continue
            elif action == "move":
                c.execute("UPDATE items SET notebook_id = ? WHERE id = ?", (notebook_id, item_id))
            elif action == "tag":
                set_tags(c, item_id, [tag.strip()], replace=False)
            elif action == "untag":
                c.execute("""DELETE FROM item_tags WHERE item_id = ? AND tag_id IN
                             (SELECT id FROM tags WHERE name = ? COLLATE NOCASE)""", (item_id, tag.strip()))
            reindex(c, item_id)
    return len(ids)


def web_link(thread_id: str, account: str | None = None) -> str:
    from .gmail_index import web_link

    return web_link(thread_id, account)


def _tasks_due(only: str | None) -> list[dict]:
    from .task_watch import AWAY

    # On a list someone shared, whether they're waiting for something is theirs to know.
    where, params = (" AND t.list = ? COLLATE NOCASE", (only,)) if only else (f" AND NOT {AWAY}", ())
    with connect() as c:
        return [dict(r) for r in c.execute(
            f"SELECT t.id FROM tasks t WHERE t.done = 0 AND t.due <= date('now', 'localtime'){where}", params)]


def stats() -> dict:
    with connect() as c:
        counts = {r["kind"]: r["n"] for r in c.execute(
            "SELECT kind, COUNT(*) AS n FROM items WHERE trashed_at IS NULL AND source NOT IN ('drive', 'gmail') GROUP BY kind")}
        drive = c.execute("SELECT COUNT(*) FROM items WHERE trashed_at IS NULL AND source = 'drive'").fetchone()[0]
        gmail = c.execute("SELECT COUNT(*) FROM items WHERE trashed_at IS NULL AND source = 'gmail'").fetchone()[0]
        trashed = c.execute("SELECT COUNT(*) FROM items WHERE trashed_at IS NOT NULL").fetchone()[0]
        pending = c.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('pending', 'running')").fetchone()[0]
        failed = c.execute("SELECT COUNT(*) FROM jobs WHERE status = 'failed'").fetchone()[0]
        pinned = c.execute("SELECT COUNT(*) FROM items WHERE pinned = 1 AND trashed_at IS NULL").fetchone()[0]
    tasks_due = len(shared_lists.gather(_tasks_due))
    return {
        "notes": sum(counts.values()),
        "all": sum(counts.values()), "drive": drive, "gmail": gmail, "pinned": pinned, "trashed": trashed, "jobs_pending": pending, "jobs_failed": failed,
        "tasks_due": tasks_due,
    }
