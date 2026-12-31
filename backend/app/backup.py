"""Daily copies of the database in data/backups, so a damaged file or a mistaken bulk delete can be undone without
any cloud setup. Stored files are not copied; back up the files folder (or use S3) for those.

To restore: stop the server, then `gunzip -c data/backups/recall-<date>.db.gz > data/recall.db`.
"""

import gzip
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from . import google_people, modules, tenant
from .config import get_settings
from .db import kv_set, now


def folder() -> Path:
    return tenant.data_dir() / "backups"


def strip_rebuildable(conn: sqlite3.Connection) -> None:
    """Empty what a restored library rebuilds by itself, which is about half a snapshot even packed: the meaning
    search passages (re-embedded), the keyword index, each item's words and the spelling list (re-indexed at the
    next start, a minute or two), and the record of finished jobs."""
    from .db import _contentless

    conn.execute("DELETE FROM chunks")
    conn.execute("DELETE FROM embed_state")
    if _contentless(conn):
        conn.execute("INSERT INTO items_fts (items_fts) VALUES ('delete-all')")
        conn.execute("DELETE FROM items_fts_content")
    else:
        conn.execute("DELETE FROM items_fts")
    conn.execute("DELETE FROM item_words")
    conn.execute("DELETE FROM vocab")
    conn.execute("DELETE FROM kv WHERE key = 'keyword_index_version'")
    conn.execute("DELETE FROM jobs WHERE status = 'done'")
    conn.commit()


def forget_unsent(conn: sqlite3.Connection) -> None:
    """Take out changes that were on their way to Google when the copy was made. By the time it is restored they have
    long been made, or are no longer wanted, and would be made again."""
    conn.execute("DELETE FROM jobs WHERE type = 'drive_push'")
    google_people.forget_unsent(conn)
    modules.forget_unsent(conn)
    conn.commit()


def snapshot() -> Path:
    """Write today's copy and drop the oldest beyond the number kept."""
    target_dir = folder()
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = f"{datetime.now(UTC):%Y-%m-%d}"
    raw = target_dir / f".recall-{stamp}.db"
    target = target_dir / f"recall-{stamp}.db.gz"
    partial = target_dir / f".recall-{stamp}.db.gz.partial"
    try:
        src = sqlite3.connect(get_settings().db_path)
        dst = sqlite3.connect(raw)
        try:
            src.backup(dst)
            forget_unsent(dst)
            strip_rebuildable(dst)
            dst.execute("VACUUM")
        finally:
            dst.close()
            src.close()
        # Written aside and renamed once whole, so a full disk can't leave a cut-off copy that counts as the newest
        # and pushes a good one out.
        # Level 3 is ten times faster than the default 9 and about 8% larger.
        with open(raw, "rb") as f_in, gzip.open(partial, "wb", compresslevel=3) as f_out:
            shutil.copyfileobj(f_in, f_out, 1024 * 1024)
        partial.replace(target)
    finally:
        raw.unlink(missing_ok=True)
        partial.unlink(missing_ok=True)
    for old in sorted(target_dir.glob("recall-*.db.gz"), reverse=True)[get_settings().local_backups:]:
        old.unlink()
    kv_set("local_backup_at", now())
    return target
