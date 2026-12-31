"""One import, from any app: what it brought in and what it left out, kept so the person can see how it went and undo
it. Undoing moves its notes to the Trash, apart from any the person has since changed."""

import hashlib
import json
import sqlite3
from collections import Counter
from collections.abc import Callable

from .. import items
from ..db import connect, new_id, now, transaction
from ..storage import get_storage

SHOWN = 10


class Run:
    """An import under way. Without an id nothing about it is kept."""

    def __init__(self, run_id: str | None = None) -> None:
        self.id = run_id
        self.created = self.skipped = 0

    @property
    def counts(self) -> dict:
        return {"created": self.created, "skipped": self.skipped}

    def id_for(self, ref: str) -> str:
        """The id a note made from `ref` will have: the same if the import is cut off and started again, so links made
        to it before then still lead to it."""
        return hashlib.sha256(f"{self.id} {ref}".encode()).hexdigest()[:32] if self.id else new_id()

    def made(self, c: sqlite3.Connection, item_id: str) -> None:
        if self.id:
            c.execute("INSERT INTO import_items (item_id, import_id, edited_at) VALUES (?, ?, (SELECT edited_at FROM items WHERE id = ?))",
                      (item_id, self.id, item_id))

    def already(self, c: sqlite3.Connection, item_id: str) -> bool:
        """Whether this import made the item itself, before it was cut off and started again."""
        return bool(self.id and c.execute("SELECT 1 FROM import_items WHERE item_id = ? AND import_id = ?",
                                          (item_id, self.id)).fetchone())

    def has(self, item_id: str) -> bool:
        """Whether this import has already made this item."""
        with connect() as c:
            return self.already(c, item_id)

    def notebook(self, c: sqlite3.Connection, name: str) -> str:
        """The notebook called this, made if there isn't one."""
        name = name.strip()[:100] or "Imported"
        existing = c.execute("SELECT id FROM notebooks WHERE name = ?", (name,)).fetchone()
        if existing:
            return existing["id"]
        nb_id = items.ensure_notebook(c, name)
        self.made_notebook(c, nb_id)
        return nb_id

    def made_notebook(self, c: sqlite3.Connection, notebook_id: str) -> None:
        if self.id:
            c.execute("UPDATE imports SET notebooks = json_insert(notebooks, '$[#]', ?) WHERE id = ?", (notebook_id, self.id))

    def made_row(self, c: sqlite3.Connection, table: str, key: list, called: str) -> None:
        """Something besides a note was brought back (portable.py). `called` is what to say it is."""
        if self.id:
            c.execute("INSERT OR REPLACE INTO import_rows (import_id, tbl, key, called) VALUES (?, ?, ?, ?)",
                      (self.id, table, json.dumps(key), called))

    def rows_made(self) -> dict[str, set[str]]:
        """The ids of what this import has made so far, by table."""
        made: dict[str, set[str]] = {}
        if self.id:
            with connect() as c:
                made["items"] = {r[0] for r in c.execute("SELECT item_id FROM import_items WHERE import_id = ?", (self.id,))}
                for r in c.execute("SELECT tbl, key FROM import_rows WHERE import_id = ?", (self.id,)):
                    made.setdefault(r["tbl"], set()).add(json.loads(r["key"])[0])
        return made

    def say_rows(self, c: sqlite3.Connection, tables: list[str], digest: Callable[[str, list], str | None]) -> None:
        """Notes what the rows brought back say, now they are whole, to tell later whether they've been changed."""
        for table in tables if self.id else []:
            for r in c.execute("SELECT key FROM import_rows WHERE import_id = ? AND tbl = ?", (self.id, table)).fetchall():
                c.execute("UPDATE import_rows SET digest = ? WHERE tbl = ? AND key = ?", (digest(table, json.loads(r["key"])), table, r["key"]))

    def expect(self, total: int, left_out: Counter | None = None) -> None:
        self._set(total=total, **({"left_out": json.dumps(left_out)} if left_out is not None else {}))

    def finish(self) -> None:
        self._set(finished_at=now(), skipped=self.skipped, error=None)

    def failed(self, error: str, for_good: bool = False) -> None:
        self._set(error=error, **({"finished_at": now()} if for_good else {}))

    def _set(self, **fields) -> None:
        if self.id:
            with transaction() as c:
                c.execute(f"UPDATE imports SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?", (*fields.values(), self.id))


def start(name: str) -> Run:
    run = Run(new_id())
    with transaction() as c:
        c.execute("INSERT INTO imports (id, name, created_at) VALUES (?, ?, ?)", (run.id, name[:200], now()))
    return run


def recent() -> list[dict]:
    with connect() as c:
        rows = c.execute(
            """SELECT r.*, (SELECT count(*) FROM import_items m WHERE m.import_id = r.id) AS created,
                      (SELECT status FROM jobs j WHERE j.type IN ('import_file', 'import_evernote') AND json_extract(j.payload, '$.import') = r.id
                       ORDER BY j.id DESC LIMIT 1) AS job
               FROM imports r ORDER BY r.created_at DESC, r.rowid DESC LIMIT ?""", (SHOWN,)).fetchall()
        return [_shown(c, r) for r in rows]


def _shown(c: sqlite3.Connection, r: sqlite3.Row) -> dict:
    if r["undone_at"]:
        state = "undone"
    elif r["error"] and (r["finished_at"] or r["job"] in (None, "failed")):
        state = "failed"
    elif r["finished_at"]:
        state = "done"
    else:
        # A job given up on without a word, such as one that took the server down.
        state = "failed" if r["job"] == "failed" else "running"
    notebooks = [n["name"] for n in c.execute(
        """SELECT DISTINCT n.name FROM import_items m JOIN items i ON i.id = m.item_id JOIN notebooks n ON n.id = i.notebook_id
           WHERE m.import_id = ? AND i.trashed_at IS NULL ORDER BY n.name""", (r["id"],))]
    return {**{k: r[k] for k in ("id", "name", "created_at", "finished_at", "total", "created", "skipped", "error")},
            "also": {a["called"]: a["n"] for a in c.execute(
                "SELECT called, count(*) AS n FROM import_rows WHERE import_id = ? AND called != '' GROUP BY called ORDER BY min(rowid)",
                (r["id"],))},
            # Reminders and the like for emails and Drive files Google hasn't brought yet.
            "waiting": c.execute("SELECT count(*) FROM waiting_rows WHERE import_id = ?", (r["id"],)).fetchone()[0],
            "state": state, "left_out": json.loads(r["left_out"]), "notebooks": notebooks}


class StillRunning(Exception):
    """An import can be undone once it has finished."""


def undo(run_id: str) -> dict:
    """Moves an import's notes to the Trash, takes away what else it brought back, and deletes the notebooks it made that
    are left empty. Whatever has changed since stays. The same export can be imported again afterwards."""
    from .. import portable

    with connect() as c:
        row = next((r for r in c.execute("SELECT * FROM imports WHERE id = ?", (run_id,))), None)
        if row is None:
            raise items.NotFound(run_id)
        if any(r["id"] == run_id and r["state"] == "running" for r in recent()):
            raise StillRunning(run_id)
        ids = [r["item_id"] for r in c.execute("SELECT item_id FROM import_items WHERE import_id = ?", (run_id,))]
    trashed = kept = 0
    # A batch per transaction, so a big import doesn't hold the write lock long enough for autosaves to time out.
    for at in range(0, len(ids), 200):
        with transaction() as c:
            for item_id in ids[at:at + 200]:
                changed = c.execute("""SELECT i.edited_at IS NOT m.edited_at AS edited, i.trashed_at FROM items i
                                         JOIN import_items m ON m.item_id = i.id WHERE i.id = ?""", (item_id,)).fetchone()
                if changed is None:
                    continue
                if changed["edited"] and not changed["trashed_at"]:
                    kept += 1
                    continue
                c.execute("UPDATE items SET trashed_at = coalesce(trashed_at, ?), source_ref = NULL WHERE id = ?", (now(), item_id))
                items.reindex(c, item_id)
                trashed += 1
    covers = []
    with transaction() as c:
        rows = c.execute("SELECT tbl, key, digest FROM import_rows WHERE import_id = ? ORDER BY rowid DESC", (run_id,)).fetchall()
        stay, files = portable.take_back(c, rows)
        kept += stay
        for table in ("import_rows", "waiting_rows", "expected_items"):
            c.execute(f"DELETE FROM {table} WHERE import_id = ?", (run_id,))
        for nb_id in json.loads(row["notebooks"]):
            if not c.execute("SELECT 1 FROM items WHERE notebook_id = ? AND trashed_at IS NULL", (nb_id,)).fetchone():
                covers.append(items.drop_notebook(c, nb_id))
        c.execute("UPDATE imports SET undone_at = ? WHERE id = ?", (now(), run_id))
    for cover in filter(None, covers):
        get_storage().delete(cover)
    for delete in files:
        delete()
    return {"trashed": trashed, "kept": kept}
