"""Everything in Harbour as plain files, so nothing is locked in: a Markdown file per item in a folder per notebook,
each item's files beside it, and a manifest.json with the metadata. What isn't a note (tasks, and what modules keep) goes
in one folder of its own, mostly as tables, along with what brings it all back when the zip is imported (portable.py). Any
part can be left out. Google Drive items stay in Drive and are left out.
"""

import contextlib
import csv
import io
import json
import logging
import os
import queue
import re
import sqlite3
import threading
import zipfile
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import BinaryIO
from urllib.parse import quote

from . import contacts, modules, portable, tenant
from .db import connect, placeholders, unpack_text
from .markdown_io import to_markdown
from .portable import Kept
from .storage import get_storage

log = logging.getLogger(__name__)


_UNSAFE = re.compile(r'[\x00-\x1f/\\:*?"<>|]+')


def safe_name(name: str, fallback: str) -> str:
    name = _UNSAFE.sub(" ", name).strip(" .")
    return re.sub(r"\s+", " ", name)[:80].strip() or fallback


def unique_name(name: str, taken: set[str], ending: str = "") -> str:
    candidate, n = name + ending, 2
    while candidate.lower() in taken:
        candidate = f"{name} ({n}){ending}"
        n += 1
    taken.add(candidate.lower())
    return candidate


def file_name(name: str, taken: set[str]) -> str:
    """A file's name for the export, keeping its ending however long the name is, since that says what opens it."""
    stem, ending = os.path.splitext(re.sub(r"\s+", " ", _UNSAFE.sub(" ", name)).strip())
    if len(ending) > 10 or " " in ending:
        stem, ending = stem + ending, ""
    return unique_name(safe_name(stem, "file"), taken, ending)


def front_matter(fields: dict) -> str:
    # JSON strings and lists are valid YAML, so values need no escaping rules of their own.
    lines = [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in fields.items() if v not in (None, "", [])]
    return "---\n" + "\n".join(lines) + "\n---\n\n"


Files = Iterator[tuple[str, str | bytes] | tuple[str, str | bytes, str]]
"""Each file's path and contents, and for one that a row has (see `Kept.attached`), which: "plants/<id>"."""


@dataclass(frozen=True)
class Part:
    """Something that goes in the export, and can be left out of it."""

    id: str
    label: str
    holds: str
    """What is in it, in a few words, for whoever is choosing: "Entries, with their pictures"."""
    rows: tuple[str, ...]
    """Where to look for whether there is any, as SQL after FROM: "habits". The part is only offered when there is."""
    write: Callable[[], Files]
    """The files for people to read, by path within the export's folder for these. Never keys, tokens or passwords."""
    tables: tuple[Kept, ...] = ()
    """What brings it all back when the export is imported: every table it is in, each after the ones it refers to."""
    restored: Callable[[Mapping[str, set[str]]], None] | None = None
    """Called once these are back, with the ids of what came, by table, for anything that is worked out from them."""


def table(columns: Iterable[str], rows: Iterable[Iterable]) -> str:
    """Rows as a spreadsheet file. It starts with a mark that makes Excel read accents and £ correctly."""
    out = io.StringIO()
    out.write("\ufeff")
    w = csv.writer(out)
    w.writerow(columns)
    w.writerows(rows)
    return out.getvalue()


NOTES = "notes"
DATA_FOLDER = "Harbour data"


def _write_tasks() -> Files:
    # Only the person's own library: a list someone shared with them is in that person's export.
    with connect() as c:
        rows = c.execute(
            """SELECT t.list, t.text, p.text AS part_of, t.due, t.time, t.repeat, t.priority, t.done, t.done_at, i.title, t.link,
                      t.created_at
               FROM tasks t LEFT JOIN tasks p ON p.id = t.parent_id
               LEFT JOIN items i ON i.id = t.item_id AND i.trashed_at IS NULL
               ORDER BY t.done, t.list IS NULL, t.list, t.due IS NULL, t.due, t.created_at""").fetchall()
    yield "Tasks.csv", table(
        ("List", "Task", "Part of", "Due", "Time", "Repeats", "Priority", "Done", "Done at", "Note", "Link", "Added"),
        ([*r[:7], "yes" if r["done"] else "no", *r[8:]] for r in rows))


def _check_task(c: sqlite3.Connection, row: dict) -> bool:
    if not str(row.get("link") or "/").startswith(("/", "https://", "http://")):
        row["link"] = row["link_title"] = None
    return True


TASKS = Part("tasks", "Tasks", "Every list, with what’s done", ("tasks",), _write_tasks, (
    Kept("tasks", order="created_at", refs={"item_id": "items"}, check=_check_task, called="Tasks"),
    Kept("task_watch", refs={"task_id": "tasks"}, with_new="task_id"),
    Kept("mention_links", refs={"holder": "tasks"}, with_new="holder", where="holder IN (SELECT id FROM tasks)"),
    Kept("mention_names", "current = 1 AND target IN (SELECT target FROM mention_links WHERE holder IN (SELECT id FROM tasks))",
         same=("target",)),
    Kept("unrelated"),
))

NOTES_PART = Part(NOTES, "Notes and files", "Recipes, receipts and documents too, by notebook", (), lambda: iter(()),
                  portable.NOTES, portable.index_items)


def _check_contact(c: sqlite3.Connection, row: dict) -> bool:
    """Only people added here come back. Nothing goes to Google by that, and one Google has listed already isn't doubled."""
    if row.get("source") != "own" or not str(row["id"]).startswith("own:"):
        return False
    tied = row.get("google")
    return not (tied and c.execute("SELECT 1 FROM contacts WHERE id = ? OR google = ?", (tied, tied)).fetchone())


def _write_contacts() -> Files:
    with connect() as c:
        rows = c.execute("SELECT name, org, phones, emails, birthday FROM contacts WHERE source = 'own' ORDER BY name").fetchall()
    yield "Contacts.csv", table(("Name", "Company", "Phone", "Email", "Birthday"), rows)


CONTACTS = Part("contacts", "Contacts you’ve added", "People added in Harbour. The rest are in Google or on your phone",
                ("contacts WHERE source = 'own'",), _write_contacts, (
    Kept("contacts", "source = 'own'", order="name", leave=("google_base", "google_at", "google_state", "google_sent"),
             check=_check_contact, called="Contacts"),
), lambda made: contacts.forget())


def every_part() -> list[Part]:
    """What an export can hold, in the order it is brought back."""
    return [NOTES_PART, TASKS, CONTACTS, *(m.exports for m in modules.load() if m.exports)]


def _parts() -> list[Part]:
    """What there is besides notes, of modules turned off too, since what they keep is still there."""
    with connect() as c:
        return [p for p in every_part()
                if any(c.execute(f"SELECT EXISTS (SELECT 1 FROM {rows})").fetchone()[0] for rows in p.rows)]


def choices() -> list[dict]:
    """What the export can hold, for choosing what goes in it."""
    return [{"id": p.id, "label": p.label, "holds": p.holds} for p in [NOTES_PART, *_parts()]]


def unknown_parts(names: Iterable[str]) -> set[str]:
    """Names that are no part of any export. Asked to leave one out, it's better to stop than to put it in."""
    return set(names) - {p.id for p in every_part()}


def write_zip(out: BinaryIO, leave_out: Collection[str] = ()) -> dict:
    """Write the export to a file object, without the parts named in `leave_out`. Returns counts of items, files and
    files missing from storage."""
    if wrong := unknown_parts(leave_out):
        raise ValueError(f"The export has no part called {', '.join(sorted(wrong))}")
    with connect() as c:
        ids = [r[0] for r in c.execute(
            "SELECT id FROM items WHERE trashed_at IS NULL AND source NOT IN ('drive', 'gmail') ORDER BY created_at")
            if NOTES not in leave_out]
        tags: dict[str, list[str]] = defaultdict(list)
        for r in c.execute("SELECT it.item_id, t.name FROM item_tags it JOIN tags t ON t.id = it.tag_id ORDER BY t.name"):
            tags[r["item_id"]].append(r["name"])
        files: dict[str, list[sqlite3.Row]] = defaultdict(list)
        for f in c.execute("SELECT * FROM files WHERE role = 'original' ORDER BY created_at"):
            files[f["item_id"]].append(f)
        reminders: dict[str, list[dict]] = defaultdict(list)
        for r in c.execute("SELECT item_id, due, text, done FROM reminders ORDER BY due"):
            reminders[r["item_id"]].append({"due": r["due"], "text": r["text"], "done": bool(r["done"])})

    taken: dict[str, set[str]] = defaultdict(set)
    manifest = []
    missing: list[str] = []
    # Where each file has been put, so what brings them back needn't have them a second time.
    placed: dict[str, str] = {}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for item in _rows(ids):
            folder = safe_name(item["notebook"] or "", "Unfiled")
            names = taken[folder]
            base = unique_name(safe_name(item["title"], "Untitled"), names)
            # Each item's files have a folder of their own, so only two in one item can clash.
            attached, filenames = [], set()
            for f in files.get(item["id"], []):
                filename = file_name(f["filename"], filenames)
                path = f"{folder}/{base} files/{filename}"
                if _add_file(z, path, f["storage_key"]):
                    attached.append((filename, path))
                    placed[f"files/{f['id']}"] = path
                else:
                    missing.append(path)
            fields = {
                "title": item["title"], "created": item["created_at"], "updated": item["updated_at"],
                "notebook": item["notebook"], "tags": tags.get(item["id"], []), "source": item["source"],
                "url": item["source_ref"] if item["source"] == "web" else None, "summary": item["summary"],
                "pinned": True if item["pinned"] else None, "icon": item["icon"] or None, "id": item["id"],
            }
            due = reminders.get(item["id"], [])
            path = f"{folder}/{base}.md"
            z.writestr(path, front_matter(fields) + _markdown(item, [(n, f"{base} files/{n}") for n, _ in attached], due))
            manifest.append({**fields, "kind": item["kind"], "path": path, "files": [p for _, p in attached], "reminders": due})
        folder = unique_name(DATA_FOLDER, {name.lower() for name in taken})
        parts = [p for p in _parts() if p.id not in leave_out]
        for p in ([] if NOTES in leave_out else [NOTES_PART]) + parts:
            _add_part(z, folder, p, placed, missing)
        z.writestr("manifest.json", json.dumps({
            "version": 1, "items": manifest, "data_folder": folder, "data": [p.label for p in parts],
            "restore": f"{folder}/{portable.FOLDER}",
            "left_out": [p["label"] for p in choices() if p["id"] in leave_out], "missing_files": missing,
        }, ensure_ascii=False, indent=1))
        # The download has already started by now, so this is the only place to say what's left out.
        if missing:
            z.writestr("Missing files.txt", "These could not be read, so they are not in this export:\n\n"
                       + "\n".join(missing) + "\n")
    return {"items": len(manifest), "files": sum(len(m["files"]) for m in manifest), "missing_files": len(missing)}


def _add_part(z: zipfile.ZipFile, folder: str, part: Part, placed: dict[str, str], missing: list[str]) -> None:
    """One part's files, and what brings it back. One that fails is said to be missing, so it doesn't cost everything
    after it."""
    try:
        for path, data, *row in part.write():
            z.writestr(f"{folder}/{path}", data)
            if row:
                placed[row[0]] = f"{folder}/{path}"
        portable.write(z, folder, part, placed)
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        log.exception("couldn't export %s", part.id)
        missing.append(f"{part.label} (some or all of it)")


def _add_file(z: zipfile.ZipFile, path: str, storage_key: str) -> bool:
    """Copy a stored file into the zip. False when it isn't in storage."""
    chunks = get_storage().open(storage_key)
    # Read the start first, so a missing file doesn't leave an empty entry in the zip.
    try:
        first = next(chunks, b"")
    except FileNotFoundError:
        return False
    with z.open(path, "w") as dest:
        dest.write(first)
        for chunk in chunks:
            dest.write(chunk)
    return True


def _markdown(item: dict, attached: list[tuple[str, str]], reminders: list[dict]) -> str:
    """An item as Markdown. `attached` is each file's name and where it is, from the item's own folder."""
    parts = [f"# {item['title'] or 'Untitled'}\n"]
    if body := to_markdown(item["body_html"], heading_style="ATX"):
        parts.append(body + "\n")
    if attached:
        parts.append("\n" + "\n".join(f"- [{name}]({quote(path)})" for name, path in attached) + "\n")
    if item["extracted_text"] and item["kind"] != "note":
        parts.append("\n## Text from the file\n\n" + item["extracted_text"].strip() + "\n")
    if reminders:
        lines = [f"- [{'x' if r['done'] else ' '}] {r['due']} {r['text']}".rstrip() for r in reminders]
        parts.append("\n## Reminders\n\n" + "\n".join(lines) + "\n")
    return "".join(parts)


EXPORT_BATCH = 200


def _rows(ids: list[str]) -> Iterator[sqlite3.Row]:
    """The items, a batch at a time: a large library's text isn't all held at once, and no read is kept open for
    the whole of a slow download. One trashed meanwhile is left out."""
    for start in range(0, len(ids), EXPORT_BATCH):
        batch = ids[start:start + EXPORT_BATCH]
        with connect() as c:
            found = {r["id"]: dict(r, extracted_text=unpack_text(r["extracted_text"])) for r in c.execute(
                "SELECT i.*, n.name AS notebook FROM items i LEFT JOIN notebooks n ON n.id = i.notebook_id "
                f"WHERE i.trashed_at IS NULL AND i.id IN ({placeholders(batch)})", batch)}
        yield from (found[i] for i in batch if i in found)


STREAM_CHUNK = 256 * 1024


class _Cancelled(Exception):
    pass


def stream_zip(leave_out: Collection[str] = ()) -> Iterator[bytes]:
    """The export as it is written, so a large library starts downloading at once and needs no spare disk space."""
    chunks: queue.Queue[bytes | BaseException | None] = queue.Queue(maxsize=32)
    cancelled = threading.Event()

    def put(chunk: bytes | BaseException | None) -> None:
        while not cancelled.is_set():
            try:
                chunks.put(chunk, timeout=1)
                return
            except queue.Full:
                continue
        raise _Cancelled

    class Out:
        """Gathers the zip's many small writes (a header, a name, a short note) into large chunks: handing each one
        across threads on its own made the download several times slower than writing the zip."""

        def __init__(self) -> None:
            self.pending = bytearray()

        def write(self, data) -> int:
            self.pending += data
            if len(self.pending) >= STREAM_CHUNK:
                self.flush()
            return len(data)

        def flush(self) -> None:
            if self.pending:
                put(bytes(self.pending))
                self.pending.clear()

    def run() -> None:
        with contextlib.suppress(_Cancelled):
            try:
                out = Out()
                write_zip(out, leave_out)
                out.flush()
            except _Cancelled:
                raise
            except BaseException as e:
                log.exception("export failed")
                put(e)
            else:
                put(None)

    threading.Thread(target=tenant.bound(run), name="recall-export", daemon=True).start()
    try:
        while True:
            chunk = chunks.get()
            if chunk is None:
                return
            if isinstance(chunk, BaseException):
                raise chunk
            yield chunk
    finally:
        cancelled.set()
