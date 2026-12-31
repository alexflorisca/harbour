import logging
import shutil
import sqlite3
import uuid
import zlib
from contextlib import contextmanager
from datetime import UTC, datetime
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Iterator

from . import modules
from .config import get_settings
from .schema import CONTENTLESS, FTS_COLUMNS, MIGRATIONS, SCHEMA
from .search.words import pack_words

log = logging.getLogger(__name__)


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def day_of(stamp: str) -> str:
    """The day it was here at a time as `now` writes it, which in UTC can be the day before or after."""
    at = datetime.fromisoformat(stamp)
    return (at if len(stamp) == 10 else (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone()).date().isoformat()


def day_starts(day: str) -> str:
    """When a day starts here, as `now` writes it, to compare with one."""
    return datetime.fromisoformat(day).astimezone(UTC).isoformat(timespec="seconds")


def placeholders(values: Collection) -> str:
    """The question marks for `IN (…)`, one for each value."""
    return ",".join("?" * len(values))


def new_id() -> str:
    return uuid.uuid4().hex


# Text pulled from files and email is stored compressed past this length: about 60% smaller.
PACK_TEXT_FROM = 256


def pack_text(text: str | None) -> str | bytes | None:
    if not text or len(text) < PACK_TEXT_FROM:
        return text
    return zlib.compress(text.encode(), 6)


def unpack_text(stored: str | bytes | None) -> str | None:
    return zlib.decompress(stored).decode() if isinstance(stored, bytes) else stored


def pack_old_texts(batch: int = 2000) -> int:
    """Compresses extracted text stored before it was packed, a batch per transaction. Returns how many rows."""
    done = after = 0
    while True:
        with transaction() as c:
            rows = c.execute(
                """SELECT rowid, extracted_text FROM items WHERE rowid > ? ORDER BY rowid LIMIT ?""", (after, batch),
            ).fetchall()
            if not rows:
                return done
            after = rows[-1]["rowid"]
            todo = [(pack_text(r["extracted_text"]), r["rowid"]) for r in rows
                    if isinstance(r["extracted_text"], str) and len(r["extracted_text"]) >= PACK_TEXT_FROM]
            c.executemany("UPDATE items SET extracted_text = ? WHERE rowid = ?", todo)
        done += len(todo)


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(get_settings().db_path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    # items.extracted_text is written through packtext() and read through untext().
    conn.create_function("packtext", 1, pack_text, deterministic=True)
    conn.create_function("untext", 1, unpack_text, deterministic=True)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    # In WAL mode this can't corrupt the database; a power cut may lose only the last moments of changes, and
    # each commit skips a disk flush.
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """A connection in autocommit mode; wrap multi-statement writes in `transaction`."""
    conn = _connect()
    try:
        yield conn
    finally:
        conn.close()


_after_commit: dict[int, list[Callable[[], None]]] = {}


def after_commit(conn: sqlite3.Connection, fn: Callable[[], None]) -> None:
    """Run `fn` once `conn`'s transaction commits (straight away outside one); dropped if it rolls back. For
    in-memory state that must only ever reflect committed data."""
    if conn.in_transaction:
        _after_commit.setdefault(id(conn), []).append(fn)
    else:
        fn()


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        # BEGIN itself can fail (the database stayed locked); a ROLLBACK then would hide that error with its own.
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        # Taken before closing, since a closed connection's id can be reused by another thread's.
        callbacks = _after_commit.pop(id(conn), [])
        conn.close()
    for fn in callbacks:
        fn()


# The worker's MAX_ATTEMPTS: a job that took the process down this often isn't tried again.
CRASHED_JOB_ATTEMPTS = 3


# Search chunks are about 2.3 KB a row, so a 4 KB page holds one and wastes nearly half of itself. Measured on a
# 340,000-chunk library: a fifth smaller, and reading the search index at startup nearly twice as fast.
PAGE_SIZE = 16384


def _repage(conn: sqlite3.Connection) -> None:
    """Moves an existing database to PAGE_SIZE. Rewrites the whole file once (about 20 s for 2 GB), so only with
    room on the disk for a second copy."""
    conn.execute(f"PRAGMA page_size = {PAGE_SIZE}")  # Takes effect at once on a new, empty database.
    if conn.execute("PRAGMA page_size").fetchone()[0] >= PAGE_SIZE:
        return
    path = Path(get_settings().db_path)
    if shutil.disk_usage(path.parent).free < path.stat().st_size * 2:
        log.warning("not enough free disk space to move the database to larger pages")
        return
    log.info("moving the database to %d-byte pages; this happens once", PAGE_SIZE)
    try:
        conn.execute("PRAGMA journal_mode = DELETE")
        conn.execute(f"PRAGMA page_size = {PAGE_SIZE}")
        conn.execute("VACUUM")
    except sqlite3.OperationalError:
        log.exception("couldn't move the database to larger pages")


# Free pages left by a large deletion or rewrite stay in the file until VACUUM. Over this share of the file, the
# next start gives them back.
RECLAIM_SHARE = 0.2


def _reclaim(conn: sqlite3.Connection) -> None:
    pages = conn.execute("PRAGMA page_count").fetchone()[0]
    free = conn.execute("PRAGMA freelist_count").fetchone()[0]
    # Rows rewritten smaller leave gaps inside pages, which the free count doesn't show; that work asks instead.
    asked = conn.execute("SELECT 1 FROM kv WHERE key = 'vacuum_wanted'").fetchone()
    if not asked and (pages < 1000 or free < pages * RECLAIM_SHARE):
        return
    path = Path(get_settings().db_path)
    if shutil.disk_usage(path.parent).free < path.stat().st_size * 2:
        return
    log.info("compacting the database (%d MB)", pages * conn.execute("PRAGMA page_size").fetchone()[0] // 2**20)
    try:
        conn.execute("DELETE FROM kv WHERE key = 'vacuum_wanted'")
        conn.execute("VACUUM")
    except sqlite3.OperationalError:
        log.exception("couldn't reclaim free space in the database")


def init_db() -> None:
    conn = _connect()
    try:
        _repage(conn)
        conn.execute("PRAGMA journal_mode = WAL")
        _drop_unique_entity_names(conn)
        conn.executescript(SCHEMA)
        _migrate(conn)
        modules.create_tables(conn)
        _skip_welcome(conn)
        _align_fts(conn)
        _drop_fts_copy(conn)
        _reclaim(conn)
        # Jobs left running by a crash would otherwise never be picked up again. The attempt still counts, so a
        # job that takes the process down (a recording too long for memory) can't crash it forever.
        conn.execute(
            """UPDATE items SET status = 'failed', error = 'Reading this stopped Harbour three times, so it was left unread.'
               WHERE id IN (SELECT item_id FROM jobs WHERE status = 'running' AND type = 'process' AND attempts >= ?)""",
            (CRASHED_JOB_ATTEMPTS,))
        conn.execute("UPDATE jobs SET error = CASE WHEN attempts >= ? THEN 'Harbour stopped each time this ran.' ELSE error END, "
                     "status = CASE WHEN attempts >= ? THEN 'failed' ELSE 'pending' END WHERE status = 'running'",
                     (CRASHED_JOB_ATTEMPTS, CRASHED_JOB_ATTEMPTS))
    finally:
        conn.close()


def optimize() -> None:
    """Refresh the statistics SQLite plans queries from. Without them it guesses, and picks an index that reads
    every item where the right one reads a hundred."""
    conn = _connect()
    try:
        # Sampling keeps this to a fraction of a second on a large library.
        conn.execute("PRAGMA analysis_limit = 1000")
        if sqlite3.sqlite_version_info >= (3, 46, 0):
            conn.execute("PRAGMA optimize = 0x10002")
        elif not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'sqlite_stat1'").fetchone():
            # Older SQLite (as in the Docker image) skips tables that have never been analysed, so it never starts.
            conn.execute("ANALYZE")
        else:
            conn.execute("PRAGMA optimize")
    finally:
        conn.close()


def _migrate(conn: sqlite3.Connection) -> None:
    for table, columns in MIGRATIONS.items():
        existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        for name, ddl in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
    conn.execute("CREATE INDEX IF NOT EXISTS items_edited ON items(edited_at) WHERE edited_at IS NOT NULL")


def _skip_welcome(conn: sqlite3.Connection) -> None:
    """Whoever already keeps things here, such as from before there was a welcome, has no need of one."""
    conn.execute("""INSERT OR IGNORE INTO kv (key, value) SELECT 'welcomed', '1'
                    WHERE EXISTS (SELECT 1 FROM items) OR EXISTS (SELECT 1 FROM tasks)""")


def _drop_unique_entity_names(conn: sqlite3.Connection) -> None:
    """The first entities table allowed one entity per name. Everything in it is found again automatically, so it is
    dropped and read afresh rather than rebuilt."""
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'entities'").fetchone()
    if row and "UNIQUE" in row[0]:
        conn.executescript("DROP TABLE IF EXISTS item_entities; DROP TABLE IF EXISTS entity_scans; DROP TABLE entities;")


def _align_fts(conn: sqlite3.Connection) -> None:
    """Give each keyword index row its item's rowid, so updates find it by key rather than scanning every row
    for item_id, which FTS can't index. Checked on every start because VACUUM, which backups run, can renumber
    rowids."""
    bad = conn.execute(
        "SELECT f.rowid, f.item_id FROM items_fts f LEFT JOIN items i ON i.rowid = f.rowid WHERE i.id IS NOT f.item_id"
    ).fetchall()
    if not bad:
        return
    if _contentless(conn):
        # No copy of the text to move, so the affected items are indexed again from their own text.
        from .items import index_keywords

        log.info("re-indexing %d items whose keyword rows no longer line up", len({r[1] for r in bad}))
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.executemany("DELETE FROM items_fts WHERE rowid = ?", [(r[0],) for r in bad])
            for item_id in {r[1] for r in bad}:
                index_keywords(conn, item_id)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        return
    columns = "item_id, title, body, extracted, summary, tags"
    conn.execute("BEGIN IMMEDIATE")
    try:
        # The old index is the one renamed, as in _drop_fts_copy.
        conn.execute("ALTER TABLE items_fts RENAME TO items_fts_old")
        conn.execute(f"CREATE VIRTUAL TABLE items_fts USING fts5({FTS_COLUMNS})")
        conn.execute(
            f"""INSERT INTO items_fts (rowid, {columns})
                SELECT i.rowid, {", ".join("f." + n for n in columns.split(", "))}
                FROM items_fts_old f JOIN items i ON i.id = f.item_id
                WHERE f.rowid IN (SELECT max(rowid) FROM items_fts_old GROUP BY item_id)""")
        conn.execute("DROP TABLE items_fts_old")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _contentless(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'items_fts'").fetchone()
    return bool(row) and "contentless_delete" in row[0]


def _drop_fts_copy(conn: sqlite3.Connection) -> None:
    """Moves a keyword index that keeps a copy of its text to one that doesn't, recording each item's words first
    from that copy. Reindexes every item once: about a minute for 100,000 emails."""
    if _contentless(conn):
        return
    need_words = not conn.execute("SELECT 1 FROM item_words LIMIT 1").fetchone()
    if not CONTENTLESS and not need_words:
        return

    if CONTENTLESS:
        log.info("moving the keyword index to one without a copy of the text; this happens once")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if need_words:
            rows = conn.execute("SELECT item_id, title, body, extracted, summary, tags FROM items_fts")
            while batch := rows.fetchmany(2000):
                conn.executemany("INSERT OR REPLACE INTO item_words (item_id, words) VALUES (?, ?)",
                                 [(r[0], pack_words(" ".join(t or "" for t in r[1:]))) for r in batch])
        if CONTENTLESS:
            # The old index is the one renamed: SQLite 3.50 leaves part of a contentless index behind when it is
            # renamed or dropped.
            conn.execute("ALTER TABLE items_fts RENAME TO items_fts_old")
            conn.execute(f"CREATE VIRTUAL TABLE items_fts USING fts5({FTS_COLUMNS})")
            conn.execute("""INSERT INTO items_fts (rowid, item_id, title, body, extracted, summary, tags)
                            SELECT rowid, item_id, title, body, extracted, summary, tags FROM items_fts_old""")
            conn.execute("DROP TABLE items_fts_old")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def kv_get(key: str) -> str | None:
    with connect() as c:
        row = c.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None


def kv_set(key: str, value: str | None) -> None:
    with connect() as c:
        if value is None:
            c.execute("DELETE FROM kv WHERE key = ?", (key,))
        else:
            c.execute(
                "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
