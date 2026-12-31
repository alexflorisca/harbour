"""Bringing back everything an export holds. Beside the files made for people to read, the export has each table's rows as
they are, and importing it puts back those that aren't in this library.

Nothing here is ever changed or doubled: something the library has already, by its id or because it is the same thing
(a notebook of that name, the same bank account), is left as it is, and what goes with it in the export goes with that one.
An import cut off part way carries on, and can be undone. The zip may have come from anywhere, so only tables and columns
Harbour knows are filled, and each table checks what must hold for its rows."""

import hashlib
import io
import json
import logging
import re
import sqlite3
import zipfile
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from itertools import chain, islice
from typing import TYPE_CHECKING, Any

from . import items
from .config import get_settings
from .db import connect, new_id, pack_text, placeholders, transaction, unpack_text
from .storage import get_storage

if TYPE_CHECKING:
    from .export import Part
    from .importers.run import Run

log = logging.getLogger(__name__)

FOLDER = "For restoring"
GOOGLE = "notes.google.jsonl"
BATCH = 200
_SAFE_ID = re.compile(r"[\w:-]{1,100}")
Row = dict[str, Any]


@dataclass(frozen=True)
class Attached:
    """The file a row stands for or has, kept outside its table or in a column too large to write as text."""

    read: Callable[[sqlite3.Row], bytes | None]
    put: Callable[[Row, bytes], None]
    """Keeps the file and points the row, not yet saved, at it."""
    drop: Callable[[Row], None] = lambda row: None
    without: Callable[[Row], bool] = lambda row: False
    """When the export hasn't the file: whether the row is worth having, changed to say it has none."""
    fill: Callable[[Row, bytes], None] | None = None
    """For a file kept outside the database: puts it back where a row that's already saved says it is."""
    at: str | None = None
    """The column that changes when the row is given another file."""


def in_storage(column: str, key: Callable[[Row], str], at: str | None = None) -> Attached:
    """A file in storage, whose key the row has in `column`. It is given a new key, never the one the export says. For a
    picture the row can do without, `at` is the column that says when it was given."""

    def read(row: sqlite3.Row) -> bytes | None:
        try:
            return get_storage().read(row[column]) if row[column] else None
        except FileNotFoundError:
            return None

    def put(row: Row, data: bytes) -> None:
        row[column] = key(row)
        get_storage().put(row[column], io.BytesIO(data), row.get("mime") or "image/jpeg")

    def drop(row: Row) -> None:
        if row.get(column):
            get_storage().delete(row[column])

    def without(row: Row) -> bool:
        if at:
            row[at] = None
        return bool(at)

    def fill(row: Row, data: bytes) -> None:
        get_storage().put(row[column], io.BytesIO(data), row.get("mime") or "image/jpeg")

    return Attached(read, put, drop, without, fill, at)


@dataclass(frozen=True)
class Kept:
    """A table whose rows go into the export as they are, and come back from it."""

    table: str
    where: str = "1"
    order: str = ""
    refs: Mapping[str, str] = field(default_factory=dict)
    """Columns that hold the id of a row of another table. One that isn't there is let go, along with the row if it can't
    be without it."""
    same: tuple[str, ...] = ()
    """Columns that make a row the same thing as one the library has under another id."""
    with_new: str = ""
    """One of `refs`: rows are only brought back along with what they belong to, not added to one that was there."""
    leave: tuple[str, ...] = ()
    """Columns that stay behind: keys and tokens, and what is worked out again."""
    attached: Attached | None = None
    check: Callable[[sqlite3.Connection, Row], bool] = lambda c, row: True
    """A last look at a row about to come back, which may change it. False leaves it out."""
    called: str = ""
    """What to call its rows when saying what came back: "Tasks". Left out for what goes without saying."""


def files_outside(c: sqlite3.Connection) -> Iterator[tuple[str, Kept, sqlite3.Row]]:
    """Every file kept outside the database besides the notes' own, for a backup: a name that changes when the file does,
    and the table and row it is for."""
    for kept in _tables().values():
        if kept.attached and kept.attached.fill and kept.table != "files":
            for row in c.execute(f"SELECT * FROM {kept.table}").fetchall():
                version = row[kept.attached.at] if kept.attached.at else ""
                if version is not None:
                    yield f"{kept.table}/{row['id']}/{version}", kept, row


def _primary_key(c: sqlite3.Connection, table: str) -> list[str]:
    return [r["name"] for r in sorted(c.execute(f"PRAGMA table_info({table})"), key=lambda r: r["pk"]) if r["pk"]]


# ---------- into the export ----------


def write(z: zipfile.ZipFile, folder: str, part: "Part", placed: Mapping[str, str]) -> None:
    """A part's rows, each on a line of its own. `placed` is where the export has put files already, by "table/id"."""
    if NOTES is part.tables:
        _google(z, f"{folder}/{FOLDER}/{GOOGLE}")
    for kept in part.tables:
        path = f"{folder}/{FOLDER}/{part.id}.{kept.table}.jsonl"
        lines = _lines(z, f"{folder}/{FOLDER}", kept, placed)
        # A zip takes one file at a time, so those with files of their own are written once those are.
        if kept.attached:
            if text := "".join(lines):
                z.writestr(path, text)
        elif (first := next(lines, None)) is not None:
            with z.open(path, "w") as out:
                for line in chain([first], lines):
                    out.write(line.encode())


def _lines(z: zipfile.ZipFile, folder: str, kept: Kept, placed: Mapping[str, str]) -> Iterator[str]:
    waiting: dict[str, list[tuple[str, str]]] = {}
    with connect() as c:
        key = _primary_key(c, kept.table)
        held = c.execute("SELECT item_id, col, row FROM waiting_rows WHERE tbl = ?", (kept.table,)).fetchall()
    whole = [r["row"] for r in held if not r["col"]]
    for r in held:
        if r["col"]:
            waiting.setdefault(r["row"], []).append((r["col"], r["item_id"]))
    for row in _rows(kept):
        values: Row = {k: row[k] for k in row.keys() if k not in kept.leave}
        if kept.attached:
            id_ = f"{kept.table}/{row['id']}"
            if id_ in placed:
                values["_file"] = placed[id_]
            elif (data := kept.attached.read(row)) is not None:
                values["_file"] = f"{folder}/files/{id_}"
                z.writestr(values["_file"], data)
        # What it leads to may itself still be waited for here.
        for column, item_id in waiting.get(_key_text(values, key), ()):
            values[column] = item_id
        yield json.dumps(values, ensure_ascii=False, default=_as_text) + "\n"
    yield from (f"{row}\n" for row in whole)


def _google(z: zipfile.ZipFile, path: str) -> None:
    """Which emails and Drive files there are, and what the person has set on each. They stay in Google, but notes, tasks
    and reminders lead to them."""
    with connect() as c:
        rows = c.execute(f"""SELECT id, source, source_ref, pinned, icon, notebook_id, CASE WHEN source = 'drive' AND NOT title_is_auto
                                    THEN title ELSE '' END AS title FROM items
                             WHERE source IN {items.SYNCED} AND source_ref IS NOT NULL AND trashed_at IS NULL""").fetchall()
        lines = [{k: r[k] for k in r.keys() if r[k]} for r in rows]
        lines += [{**json.loads(r["marks"]), "id": r["id"], "source": r["source"], "source_ref": r["source_ref"]}
                  for r in c.execute("SELECT * FROM expected_items")]
    if lines:
        z.writestr(path, "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines))


def _key_text(row: Mapping[str, Any], key: Iterable[str]) -> str:
    return json.dumps([row.get(k) for k in key])


def _as_text(value: object) -> str | None:
    """Text kept compressed is written as text. No other column of a table that is kept has anything but text in it."""
    return unpack_text(value) if isinstance(value, bytes) else str(value)


def _rows(kept: Kept) -> Iterator[sqlite3.Row]:
    """The rows, a batch at a time where they have ids, so no read is kept open for the whole of a slow download."""
    order = f"ORDER BY {kept.order}" if kept.order else ""
    with connect() as c:
        if _primary_key(c, kept.table) != ["id"]:
            yield from c.execute(f"SELECT * FROM {kept.table} WHERE {kept.where} {order}").fetchall()
            return
        ids = [r[0] for r in c.execute(f"SELECT id FROM {kept.table} WHERE {kept.where} {order}")]
    for at in range(0, len(ids), BATCH):
        batch = ids[at:at + BATCH]
        with connect() as c:
            found = {r["id"]: r for r in c.execute(f"SELECT * FROM {kept.table} WHERE id IN ({placeholders(batch)})", batch)}
        yield from (found[i] for i in batch if i in found)


# ---------- out of it ----------


def folder_of(z: zipfile.ZipFile) -> str | None:
    """Where a zip has what a restore needs, if it is an export of Harbour's that can be restored."""
    try:
        with z.open("manifest.json") as f:
            manifest = json.loads(f.read())
    except (KeyError, ValueError, RuntimeError, zipfile.BadZipFile):
        return None
    folder = manifest.get("restore") if isinstance(manifest, dict) else None
    if not isinstance(folder, str) or not folder:
        return None
    # One someone has taken files out of still has its notes as Markdown.
    return folder if any(n.startswith(f"{folder}/") and n.endswith(".jsonl") for n in z.namelist()) else None


def restore(z: zipfile.ZipFile, folder: str, run: "Run") -> dict:
    from .export import every_part

    names = set(z.namelist())
    parts = [(p, [k for k in p.tables if f"{folder}/{p.id}.{k.table}.jsonl" in names]) for p in every_part()]
    known = {f"{folder}/{p.id}.{k.table}.jsonl" for p, tables in parts for k in tables} | {f"{folder}/{GOOGLE}"}
    newer = sum(n.startswith(f"{folder}/") and n.endswith(".jsonl") and n not in known for n in names)
    run.expect(sum(1 for _ in _read(z, f"{folder}/notes.items.jsonl")) if f"{folder}/notes.items.jsonl" in names else 0,
               {"kinds of thing only a newer Harbour knows": newer} if newer else {})
    back = _Restoring(z, run)
    google = f"{folder}/{GOOGLE}" if f"{folder}/{GOOGLE}" in names else None
    for part, tables in parts:
        for kept in tables:
            # Before anything that leads to them, but they can be in a notebook.
            if google and kept.table != "notebooks":
                back.google(google)
                google = None
            back.table(kept, f"{folder}/{part.id}.{kept.table}.jsonl")
        if google:
            back.google(google)
            google = None
        if tables and part.restored:
            part.restored(back.made)
        if tables:
            with transaction() as c:
                run.say_rows(c, [k.table for k in tables], lambda table, values, c=c: digest(c, table, values))
    return run.counts


def _read(z: zipfile.ZipFile, path: str) -> Iterator[Row]:
    with z.open(path) as f:
        for line in io.TextIOWrapper(f, "utf-8", newline="\n"):
            try:
                row = json.loads(line)
            except ValueError:
                log.warning("a line of %s can't be read", path)
                continue
            if isinstance(row, dict) and all(v is None or isinstance(v, str | int | float) for v in row.values()):
                yield row


class _Restoring:
    def __init__(self, z: zipfile.ZipFile, run: "Run") -> None:
        self.z, self.run = z, run
        # The id something in the export has here, where that is another.
        self.here: dict[str, dict[str, str]] = {}
        # What this import has made, by table: also before it was cut off, so what goes with that still comes.
        self.made: dict[str, set[str]] = run.rows_made()

    def google(self, path: str) -> None:
        """Emails and Drive files not here yet are expected, to be given the ids they had."""
        rows = _read(self.z, path)
        while batch := list(islice(rows, BATCH)):
            with transaction() as c:
                for row in batch:
                    self._expect(c, row)

    def _expect(self, c: sqlite3.Connection, row: Row) -> None:
        id_, source, ref = str(row.get("id")), row.get("source"), row.get("source_ref")
        if not _ID.fullmatch(id_) or source not in items.SYNCED or not ref or not isinstance(ref, str):
            return
        if c.execute("SELECT 1 FROM items WHERE id = ?", (id_,)).fetchone():
            return
        here = c.execute("SELECT id FROM items WHERE source = ? AND source_ref = ?", (source, ref)).fetchone()
        if not here:
            marks = {k: row[k] for k in MARKS if row.get(k)}
            if nb := marks.get("notebook_id"):
                marks["notebook_id"] = self.here.get("notebooks", {}).get(str(nb), nb)
            c.execute("INSERT OR IGNORE INTO expected_items (id, source, source_ref, marks, import_id) VALUES (?, ?, ?, ?, ?)",
                      (id_, source, ref, json.dumps(marks), self.run.id))
            here = c.execute("SELECT id FROM expected_items WHERE source = ? AND source_ref = ?", (source, ref)).fetchone()
        if here and here["id"] != id_:
            self.here.setdefault("items", {})[id_] = here["id"]

    def table(self, kept: Kept, path: str) -> None:
        with connect() as c:
            about = {r["name"]: r for r in c.execute(f"PRAGMA table_info({kept.table})")}
            key = _primary_key(c, kept.table)
        columns = [name for name in about if name not in kept.leave]
        optional = {r for r in kept.refs if not about[r]["notnull"] and not about[r]["pk"]}
        batch: list[Row] = []
        for row in _read(self.z, path):
            batch.append(row)
            if len(batch) == BATCH:
                self._save(kept, batch, columns, key, optional)
                batch = []
        self._save(kept, batch, columns, key, optional)

    def _save(self, kept: Kept, rows: list[Row], columns: list[str], key: list[str], optional: set[str]) -> None:
        wanted, whole = [], []
        # What a row leads to that is still to come from Google.
        later: dict[str, dict[str, str]] = {}
        with connect() as c:
            for row in rows:
                to_come: dict[str, str] = {}
                if not (new := self._wanted(c, kept, row, columns, key, optional, to_come)):
                    continue
                if needed := next((i for column, i in to_come.items() if column not in optional), None):
                    whole.append((needed, new))
                    continue
                wanted.append((new, row.get("_file")))
                if to_come:
                    later[_key_text(new, key)] = to_come
        if whole:
            with transaction() as c:
                for item_id, row in whole:
                    _wait(c, item_id, kept.table, "", json.dumps(row, ensure_ascii=False), self.run.id)
        # Files are stored before the transaction, so it doesn't hold the write lock.
        ready = [row for row, file in wanted if not kept.attached or self._attach(kept.attached, row, file)]
        if not ready:
            return
        with transaction() as c:
            for row in ready:
                try:
                    saved = c.execute(f"INSERT OR IGNORE INTO {kept.table} ({', '.join(row)}) VALUES ({placeholders(row)})",
                                      [*row.values()]).rowcount
                except sqlite3.IntegrityError as e:
                    log.warning("couldn't bring back a row of %s: %s", kept.table, e)
                    saved = 0
                if saved:
                    self._saved(c, kept, row, key)
                    for column, item_id in later.get(_key_text(row, key), {}).items():
                        _wait(c, item_id, kept.table, column, _key_text(row, key), self.run.id)
                else:
                    self.run.skipped += kept.table == "items"
                    if kept.attached:
                        kept.attached.drop(row)

    def _wanted(self, c: sqlite3.Connection, kept: Kept, given: Row, columns: list[str], key: list[str],
                optional: set[str], to_come: dict[str, str]) -> Row | None:
        """The row as it will be here, or None when it's here already or can't be. `to_come` is filled with the columns
        that lead to an email or Drive file still to come from Google."""
        row = {k: given[k] for k in columns if k in given}
        # Ids become addresses and the names of files.
        if "id" in row and not _SAFE_ID.fullmatch(str(row["id"])):
            return None
        if any(row.get(k) is None for k in key if k != "id") or ("id" in key and "id" in columns and not row.get("id")):
            return None
        for column, table in kept.refs.items():
            if not (id_ := row.get(column)):
                continue
            row[column] = id_ = self.here.get(table, {}).get(str(id_), id_)
            if c.execute(f"SELECT 1 FROM {table} WHERE id = ?", (id_,)).fetchone():
                continue
            if table == "items" and c.execute("SELECT 1 FROM expected_items WHERE id = ?", (id_,)).fetchone():
                to_come[column] = id_
                if column not in optional:
                    continue
            elif column not in optional:
                return None
            row[column] = None
        if kept.with_new and not to_come and not _is_google(c, kept, row) and row.get(kept.with_new) not in self.made.get(kept.refs[kept.with_new], ()):
            return None
        at_key = [k for k in key if k in row]
        if at_key and c.execute(f"SELECT 1 FROM {kept.table} WHERE {' AND '.join(f'{k} = ?' for k in at_key)}",
                                [row[k] for k in at_key]).fetchone():
            self.run.skipped += kept.table == "items" and row["id"] not in self.made.get("items", ())
            return None
        if kept.same and all(row.get(k) not in (None, "") for k in kept.same):
            twin = c.execute(f"SELECT {key[0]} FROM {kept.table} WHERE {' AND '.join(f'{k} = ?' for k in kept.same)}",
                             [row[k] for k in kept.same]).fetchone()
            if twin:
                if row.get("id"):
                    self.here.setdefault(kept.table, {})[str(row["id"])] = twin[0]
                self.run.skipped += kept.table == "items"
                return None
        return row if kept.check(c, row) else None

    def _attach(self, attached: Attached, row: Row, path: object) -> bool:
        try:
            info = self.z.getinfo(str(path)) if path else None
        except KeyError:
            info = None
        if not info or info.file_size > get_settings().max_file_mb * 1024 * 1024:
            return attached.without(row)
        attached.put(row, self.z.read(info))
        return True

    def _saved(self, c: sqlite3.Connection, kept: Kept, row: Row, key: list[str]) -> None:
        if "id" in row:
            self.made.setdefault(kept.table, set()).add(row["id"])
        if kept.table == "items":
            self.run.created += 1
            self.run.made(c, row["id"])
        elif kept.table == "notebooks":
            self.run.made_notebook(c, row["id"])
        elif not kept.with_new or _is_google(c, kept, row):
            self.run.made_row(c, kept.table, [row[k] for k in key], kept.called)
            if kept.table == "item_tags":
                items.reindex(c, row["item_id"])


def _is_google(c: sqlite3.Connection, kept: Kept, row: Row) -> bool:
    """Whether a row belongs to an email or Drive file, which no import makes."""
    return kept.refs.get(kept.with_new) == "items" and bool(c.execute(
        f"SELECT 1 FROM items WHERE id = ? AND source IN {items.SYNCED}", (row[kept.with_new],)).fetchone())


# ---------- what waits for Google ----------


def _wait(c: sqlite3.Connection, item_id: str, table: str, column: str, row: str, import_id: str | None) -> None:
    c.execute("INSERT OR IGNORE INTO waiting_rows (item_id, tbl, col, row, import_id) VALUES (?, ?, ?, ?, ?)",
              (item_id, table, column, row, import_id))


def expected(c: sqlite3.Connection, source: str, source_ref: str) -> str | None:
    """The id an email or Drive file had in the library an export came from, if it is waited for."""
    row = c.execute("""SELECT id FROM expected_items e WHERE source = ? AND source_ref = ?
                       AND NOT EXISTS (SELECT 1 FROM items WHERE id = e.id)""", (source, source_ref)).fetchone()
    return row["id"] if row else None


def arrived(c: sqlite3.Connection, item_id: str) -> None:
    """An email or Drive file that was waited for is here: puts back what the person set on it, and what belongs to it."""
    marks = json.loads(c.execute("SELECT marks FROM expected_items WHERE id = ?", (item_id,)).fetchone()["marks"])
    if not c.execute("SELECT 1 FROM notebooks WHERE id = ?", (marks.get("notebook_id"),)).fetchone():
        marks.pop("notebook_id", None)
    if marks.get("title"):
        marks["title_is_auto"] = 0
    if marks:
        c.execute(f"UPDATE items SET {', '.join(f'{k} = ?' for k in marks)} WHERE id = ?", (*marks.values(), item_id))
    tables = _tables()
    for r in c.execute("SELECT * FROM waiting_rows WHERE item_id = ?", (item_id,)).fetchall():
        try:
            _place(c, r, tables.get(r["tbl"]))
        except sqlite3.IntegrityError as e:
            # What else it needs has been deleted since.
            log.info("couldn't bring back a row of %s: %s", r["tbl"], e)
    c.execute("DELETE FROM waiting_rows WHERE item_id = ?", (item_id,))
    c.execute("DELETE FROM expected_items WHERE id = ?", (item_id,))


def _place(c: sqlite3.Connection, waiting: sqlite3.Row, kept: Kept | None) -> None:
    from .importers.run import Run

    table, row = waiting["tbl"], json.loads(waiting["row"])
    key = _primary_key(c, table)
    if waiting["col"]:
        # Leading there doesn't count as a change made since the import.
        before = digest(c, table, row)
        c.execute(f"UPDATE {table} SET {waiting['col']} = ? WHERE {' AND '.join(f'{k} = ?' for k in key)} AND {waiting['col']} IS NULL",
                  (waiting["item_id"], *row))
        c.execute("UPDATE import_rows SET digest = ? WHERE tbl = ? AND key = ? AND digest = ?",
                  (digest(c, table, row), table, json.dumps(row), before))
    elif c.execute(f"INSERT OR IGNORE INTO {table} ({', '.join(row)}) VALUES ({placeholders(row)})", [*row.values()]).rowcount and kept:
        run = Run(waiting["import_id"])
        run.made_row(c, table, [row[k] for k in key], kept.called)
        c.execute("UPDATE import_rows SET digest = ? WHERE tbl = ? AND key = ?",
                  (digest(c, table, [row[k] for k in key]), table, json.dumps([row[k] for k in key])))


# ---------- and undoing that ----------


def _tables() -> dict[str, Kept]:
    from .export import every_part

    return {k.table: k for p in every_part() for k in p.tables}


def _belonging(table: str, only_with_it: bool) -> list[tuple[str, str]]:
    """The tables whose rows belong to one of this table's, and the column that says which."""
    return [(k.table, column) for k in _tables().values() for column, to in k.refs.items()
            if to == table and (k.with_new == column) == only_with_it]


def digest(c: sqlite3.Connection, table: str, values: list) -> str | None:
    """What a row says, along with what is part of it (a habit's days), to tell later whether it has changed. None when
    it's gone."""
    row = c.execute(f"SELECT * FROM {table} WHERE {' AND '.join(f'{k} = ?' for k in _primary_key(c, table))}", values).fetchone()
    if not row:
        return None
    said = hashlib.sha256(repr(tuple(row)).encode())
    for part, column in _belonging(table, only_with_it=True):
        for r in c.execute(f"SELECT * FROM {part} WHERE {column} = ? ORDER BY 1, 2", (values[0],)):
            said.update(repr(tuple(r)).encode())
    return said.hexdigest()


def take_back(c: sqlite3.Connection, rows: Iterable[sqlite3.Row]) -> tuple[int, list[Callable[[], None]]]:
    """Deletes the rows an import brought back, given last first. Those changed since stay, and so does what something
    added since belongs to. Returns how many stay, and the files to delete once this is saved."""
    tables = _tables()
    stay, files = 0, []
    for r in rows:
        kept = tables.get(r["tbl"])
        if not kept:
            continue
        key, values = _primary_key(c, kept.table), json.loads(r["key"])
        now = digest(c, kept.table, values)
        if now is None:
            continue
        if now != r["digest"] or any(c.execute(f"SELECT 1 FROM {table} WHERE {column} = ? LIMIT 1", (values[0],)).fetchone()
                                     for table, column in _belonging(kept.table, only_with_it=False)):
            stay += bool(kept.called)
            continue
        where = " AND ".join(f"{k} = ?" for k in key)
        if kept.attached:
            row = dict(c.execute(f"SELECT * FROM {kept.table} WHERE {where}", values).fetchone())
            files.append(lambda drop=kept.attached.drop, row=row: drop(row))
        c.execute(f"DELETE FROM {kept.table} WHERE {where}", values)
    return stay, files


# ---------- notes ----------

_ID = re.compile(r"[0-9a-f]{32}")
_OWN = "trashed_at IS NULL AND source NOT IN ('drive', 'gmail')"
_LIVE = f"item_id IN (SELECT id FROM items WHERE {_OWN})"
# What the person puts on an email or Drive file too, unlike what is worked out from it.
_LIVE_ANYWHERE = "item_id IN (SELECT id FROM items WHERE trashed_at IS NULL)"
# What the person can set on one: columns of `items`.
MARKS = ("pinned", "icon", "notebook_id", "title")
# What the person chose about the app itself. Nothing here signs in to anything.
SETTINGS = ("sidebar_layout", "home_buttons", "modules_off", "shortcuts")


def settings(*keys: str) -> Kept:
    """Choices a part keeps in `kv`. One made here already stays."""
    return Kept("kv", f"key IN ({', '.join(repr(k) for k in keys)})", check=lambda c, row: row["key"] in keys)


def _check_item(c: sqlite3.Connection, row: Row) -> bool:
    if not _ID.fullmatch(str(row["id"])) or row.get("source") in ("drive", "gmail") or row.get("trashed_at"):
        return False
    row["body_text"] = items.html_to_text(row.get("body_html") or "")
    row["extracted_text"] = pack_text(row.get("extracted_text") or "")
    row["status"], row["error"] = "ready", None
    return True


def _check_file(c: sqlite3.Connection, row: Row) -> bool:
    return bool(_ID.fullmatch(str(row["id"]))) and row.get("role") == "original"


def index_items(made: Mapping[str, set[str]]) -> None:
    """Makes notes just brought back findable, and joins them up, now that all there is to link to is there."""
    ids = sorted(made.get("items", ()))
    for at in range(0, len(ids), BATCH):
        with transaction() as c:
            for item_id in ids[at:at + BATCH]:
                if not (row := c.execute("SELECT body_html, source FROM items WHERE id = ?", (item_id,)).fetchone()):
                    continue
                if row["body_html"]:
                    items.update_links(c, item_id, row["body_html"])
                    for dst in {*items.ITEM_LINK_RE.findall(row["body_html"])}:
                        if c.execute("SELECT 1 FROM expected_items WHERE id = ?", (dst,)).fetchone():
                            _wait(c, dst, "links", "", json.dumps({"src": item_id, "dst": dst}), None)
                items.reindex(c, item_id)
                if c.execute("SELECT 1 FROM files WHERE item_id = ? AND processed = 0", (item_id,)).fetchone():
                    c.execute("UPDATE items SET status = 'processing' WHERE id = ?", (item_id,))
                    items.enqueue(c, "process", item_id, priority=items.PRIORITY_EXTRACT)


NOTES = (
    Kept("notebooks", same=("name",), leave=("cover_key",),
         attached=in_storage("cover_key", lambda row: f"notebooks/{new_id()}.jpg", at="cover_at")),
    Kept("items", _OWN, "created_at", refs={"notebook_id": "notebooks"}, same=("source", "source_ref"),
         leave=("body_text",), check=_check_item),
    Kept("files", f"role = 'original' AND {_LIVE}", "created_at", refs={"item_id": "items"}, with_new="item_id",
         leave=("storage_key",), check=_check_file, attached=in_storage(
             "storage_key", lambda row: f"{row['item_id'][:2]}/{row['item_id']}/{row['id']}")),
    Kept("tags", same=("name",)),
    Kept("item_tags", _LIVE_ANYWHERE, refs={"item_id": "items", "tag_id": "tags"}, with_new="item_id"),
    Kept("auto_tags", same=("name",)),
    Kept("item_auto_tags", _LIVE, refs={"item_id": "items", "tag_id": "auto_tags"}, with_new="item_id"),
    Kept("auto_tag_reads", _LIVE, refs={"item_id": "items"}, with_new="item_id"),
    Kept("reminders", _LIVE_ANYWHERE, refs={"item_id": "items"}, with_new="item_id", called="Reminders on emails and files"),
    # Its ids are only numbers, which something else has here.
    Kept("revisions", _LIVE, "id", refs={"item_id": "items"}, with_new="item_id", same=("item_id", "created_at"), leave=("id",)),
    Kept("dup_dismissed"),
    Kept("saved_searches", same=("name", "query"), called="Saved searches"),
    settings(*SETTINGS),
)
