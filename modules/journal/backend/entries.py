"""Journal entries: plain text, each belonging to a day, some with files brought in from older notes."""

from datetime import UTC, datetime
from uuid import NAMESPACE_OID, uuid5

from app.db import connect, placeholders, transaction


def recent(limit: int, q: str = "") -> dict:
    """The latest days' entries, newest first, and whether there are more before them. With `q`, only those with every
    word of it."""
    words = q.split()
    where = " AND ".join(["instr(lower(text), lower(?)) > 0"] * len(words)) or "1"
    with connect() as c:
        rows = c.execute(f"SELECT id, day, text, written_at FROM journal_entries WHERE {where} "
                         "ORDER BY day DESC, written_at DESC LIMIT ?", (*words, limit + 1)).fetchall()
        found = [{**dict(r), "files": []} for r in rows[:limit]]
        by_id = {e["id"]: e for e in found}
        for f in c.execute(f"SELECT id, entry_id, filename, mime FROM journal_files WHERE entry_id IN ({placeholders(by_id)}) "
                           "ORDER BY rowid", [*by_id]):
            by_id[f["entry_id"]]["files"].append({"id": f["id"], "filename": f["filename"], "mime": f["mime"]})
    return {"entries": found, "more": len(rows) > limit}


def has_files(entry_id: str) -> bool:
    with connect() as c:
        return c.execute("SELECT 1 FROM journal_files WHERE entry_id = ? LIMIT 1", (entry_id,)).fetchone() is not None


def file(file_id: str) -> dict | None:
    with connect() as c:
        r = c.execute("SELECT filename, mime, data FROM journal_files WHERE id = ?", (file_id,)).fetchone()
    return dict(r) if r else None


def add(entry_id: str, day: str, text: str, written_at: datetime) -> None:
    """Keeps a new entry. The same one sent again changes nothing."""
    with transaction() as c:
        c.execute("INSERT OR IGNORE INTO journal_entries (id, day, text, written_at) VALUES (?, ?, ?, ?)",
                  (entry_id, day, text, written_at.astimezone(UTC).isoformat(timespec="seconds")))


def _apart(entry_id: str, text: str) -> str:
    """The id of an entry kept apart from another it was an edit of."""
    return uuid5(NAMESPACE_OID, f"{entry_id}:{text}").hex


def change(entry_id: str, changes: dict, was: str | None = None) -> bool:
    """`was` is the text the edit began from. There are no older versions to go back to, so when an entry has been
    changed or deleted elsewhere since, both texts are kept: the edited one as an entry of its own on the same day."""
    fields = {k: v for k, v in changes.items() if k in ("day", "text")}
    with transaction() as c:
        if was is not None and "text" in fields and fields["text"] == was:
            del fields["text"]
        elif was is not None and "text" in fields and not fields["text"]:
            # Emptied, which was meant for the words that were there.
            now = c.execute("SELECT text FROM journal_entries WHERE id = ?", (entry_id,)).fetchone()
            if now and now["text"] != was:
                del fields["text"]
        elif was is not None and fields.get("text"):
            text = fields["text"]
            now = c.execute("SELECT day, text, written_at FROM journal_entries WHERE id = ?", (entry_id,)).fetchone()
            # An edit of a text already kept apart changes that one.
            if c.execute("UPDATE journal_entries SET id = ?, text = ?, day = coalesce(?, day) WHERE id = ?",
                         (_apart(entry_id, text), text, fields.get("day"), _apart(entry_id, was))).rowcount:
                return True
            if now and now["text"] not in (was, text):
                c.execute("INSERT OR IGNORE INTO journal_entries (id, day, text, written_at) VALUES (?, ?, ?, ?)",
                          (_apart(entry_id, text), fields.get("day") or now["day"], text, now["written_at"]))
                return True
            if not now and "day" in fields:
                c.execute("INSERT INTO journal_entries (id, day, text, written_at) VALUES (?, ?, ?, ?)",
                          (entry_id, fields["day"], text, datetime.now(UTC).isoformat(timespec="seconds")))
                return True
        if not fields:
            return c.execute("SELECT 1 FROM journal_entries WHERE id = ?", (entry_id,)).fetchone() is not None
        return c.execute(f"UPDATE journal_entries SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                         [*fields.values(), entry_id]).rowcount > 0


def delete(entry_id: str) -> bool:
    """Deletes an entry for good: a private one shouldn't linger in the trash."""
    with transaction() as c:
        return c.execute("DELETE FROM journal_entries WHERE id = ?", (entry_id,)).rowcount > 0
