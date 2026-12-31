"""Back up Harbour to Google Drive. Local storage stays the source of truth; Drive holds copies.

Layout in Drive: "Harbour backup/files" holds every stored file (the notes' own, plants' photos and so on), "Harbour backup/database" holds
daily snapshots of the SQLite database. Restoring needs both.
"""

import gzip
import json
import logging
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from uuid import uuid4

import requests
from google.auth.exceptions import TransportError

from . import modules, portable
from .backup import forget_unsent, strip_rebuildable
from .config import get_settings
from .db import connect, init_db, kv_get, kv_set, now, transaction
from .importers import gdrive
from .jobs.indexing import keyword_reindex
from .storage import get_storage

log = logging.getLogger(__name__)

APP_PROPS = {"recall": "backup"}
ROOT_NAME = "Harbour backup"
# Made before the app was renamed from Recall; still used when it is there, so existing backups carry on.
LEGACY_ROOT_NAME = "Recall backup"
KEEP_SNAPSHOTS = 14
SNAPSHOT = re.compile(r"recall-[\d-]+\.db\.gz")
SNAPSHOT_EVERY = timedelta(hours=24)
# Copies of permanently deleted files are kept this long, so a restored older snapshot still has them.
KEEP_DELETED = timedelta(days=30)


def enabled() -> bool:
    return kv_get("drive_backup") == "on"


def set_enabled(on: bool) -> None:
    kv_set("drive_backup", "on" if on else None)


def _find_folder(name: str, parent: str | None) -> str | None:
    q = (f"name = '{name}' and mimeType = '{gdrive.FOLDER}' and trashed = false "
         f"and appProperties has {{ key='recall' and value='backup' }}")
    if parent:
        q += f" and '{parent}' in parents"
    found = gdrive.get_json("/files", q=q, fields="files(id)", pageSize=1)["files"]
    return found[0]["id"] if found else None


def _usable(folder_id: str | None) -> bool:
    if not folder_id:
        return False
    try:
        return not gdrive.get_json(f"/files/{folder_id}", fields="trashed").get("trashed")
    except gdrive.DriveError:
        return False


def folders(create: bool = True) -> dict | None:
    cached = json.loads(kv_get("drive_backup_folders") or "null")
    if cached and _usable(cached.get("root")) and _usable(cached.get("files")):
        return cached
    root = _find_folder(ROOT_NAME, None) or _find_folder(LEGACY_ROOT_NAME, None)
    if not root and not create:
        return None
    root = root or gdrive.create_folder(ROOT_NAME, None, APP_PROPS)
    out = {"root": root}
    for sub in ("files", "database"):
        out[sub] = _find_folder(sub, root)
        if not out[sub] and create:
            out[sub] = gdrive.create_folder(sub, root, APP_PROPS)
            if sub == "files":
                # The copies made so far went with the old folder: upload every file again.
                with connect() as c:
                    c.execute("DELETE FROM backups")
    kv_set("drive_backup_folders", json.dumps(out))
    return out


OUTAGE = re.compile(r"Drive API (403|429|5\d\d)")


def backup_files(target: str) -> tuple[int, Exception | None]:
    """Upload files not yet backed up. Returns how many were, and the error that stopped the run early, if any."""
    storage = get_storage()

    def stored(key: str) -> Path | bytes:
        data = storage.local_path(key) or storage.read(key)
        if isinstance(data, Path) and not data.is_file():
            raise FileNotFoundError(data)
        return data

    with connect() as c:
        pending = c.execute(
            """SELECT f.id, f.storage_key, f.filename, f.mime FROM files f
               LEFT JOIN backups b ON b.file_id = f.id
               WHERE b.file_id IS NULL ORDER BY f.created_at"""
        ).fetchall()
        have = {r[0] for r in c.execute("SELECT file_id FROM backups")}
        others = [(id_, kept.attached.read, row) for id_, kept, row in portable.files_outside(c) if id_ not in have]
    waiting = [(f["id"], f"{f['id']}-{f['filename']}", f["mime"], partial(stored, f["storage_key"])) for f in pending]
    waiting += [(id_, id_.replace("/", "-"), "application/octet-stream", partial(read, row)) for id_, read, row in others]
    done = failures = 0
    stopped = None
    for file_id, filename, mime, read in waiting:
        # A file missing from storage is skipped; it mustn't stop the rest, or the database snapshot after them.
        try:
            data = read()
        except Exception:
            log.exception("couldn't read %s to back it up", filename)
            continue
        if data is None:
            continue
        try:
            drive_id = gdrive.upload(filename, data, mime, target, {**APP_PROPS, "file_id": file_id})
        except gdrive.NotConnected:
            raise
        except Exception as e:
            log.exception("couldn't back up %s", filename)
            # A quota, rate limit or network outage fails every upload, so stop rather than try them all. Any
            # other failure is about the file, which mustn't hold back the files after it.
            if isinstance(e, (requests.RequestException, TransportError)) or OUTAGE.search(str(e)):
                failures += 1
                if failures >= 3:
                    stopped = e
                    break
            continue
        failures = 0
        with connect() as c:
            c.execute("INSERT OR REPLACE INTO backups (file_id, drive_id, uploaded_at) VALUES (?, ?, ?)",
                      (file_id, drive_id, now()))
        done += 1
    return done, stopped


def prune_deleted() -> None:
    cutoff = (datetime.now(UTC) - KEEP_DELETED).isoformat(timespec="seconds")
    with transaction() as c:
        there = {r[0] for r in c.execute("SELECT id FROM files")} | {id_ for id_, _, _ in portable.files_outside(c)}
        for r in c.execute("SELECT file_id, missing_since FROM backups").fetchall():
            if (r["file_id"] in there) != (r["missing_since"] is None):
                c.execute("UPDATE backups SET missing_since = ? WHERE file_id = ?",
                          (None if r["file_id"] in there else now(), r["file_id"]))
        expired = c.execute("SELECT file_id, drive_id FROM backups WHERE missing_since < ?", (cutoff,)).fetchall()
    for row in expired:
        # Tidying up mustn't stop the database snapshot after it: a file that can't be deleted now is tried again
        # on the next backup.
        try:
            gdrive.delete_own(row["drive_id"])
        except gdrive.DriveError as e:
            log.warning("couldn't delete the backup of a deleted file: %s", e)
            if gdrive.is_transient(e):
                return
            continue
        with connect() as c:
            c.execute("DELETE FROM backups WHERE file_id = ?", (row["file_id"],))


# Google sign-ins (other accounts' keys end in "@<id>") and AI keys.
SECRET_KEYS = ("gdrive_credentials", "gdrive_credentials@*", "gdrive_oauth", "gdrive_oauth@*", "ai_key:*", "evernote_*",
               "mail_secret@*")


def forget_secrets(conn: sqlite3.Connection) -> None:
    """Take out what signs in to other services: Google, banks, AI. A copy in Drive is a way in to all of them for
    anyone who gets into the Drive. Restore keeps the new install's own; the rest are connected again."""
    conn.executemany("DELETE FROM kv WHERE key GLOB ?", [(k,) for k in SECRET_KEYS])
    modules.forget_secrets(conn)
    conn.commit()


def _library() -> str:
    """This library's own mark on its snapshots. It is in them too, so a restored library carries on with it."""
    if not kv_get("library_id"):
        kv_set("library_id", uuid4().hex)
    return kv_get("library_id")


def snapshot(target: str) -> str:
    library = _library()
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "recall.db"
        src = sqlite3.connect(get_settings().db_path)
        dst = sqlite3.connect(raw)
        try:
            src.backup(dst)
            forget_secrets(dst)
            forget_unsent(dst)
            strip_rebuildable(dst)
            # VACUUM rewrites the file so the deleted secrets' bytes don't linger in free pages.
            dst.execute("VACUUM")
        finally:
            dst.close()
            src.close()
        packed = Path(tmp) / "recall.db.gz"
        # Level 3 is ten times faster than the default 9 and about 8% larger.
        with open(raw, "rb") as f_in, gzip.open(packed, "wb", compresslevel=3) as f_out:
            shutil.copyfileobj(f_in, f_out, 1024 * 1024)
        raw.unlink()
        name = f"recall-{datetime.now(UTC):%Y-%m-%d-%H%M}.db.gz"
        gdrive.upload(name, packed, "application/gzip", target, {**APP_PROPS, "library": library})
    found = gdrive.get_json(
        "/files", q=f"'{target}' in parents and trashed = false", orderBy="createdTime desc",
        fields="files(id, name, appProperties)", pageSize=100,
    )["files"]
    kv_set("drive_backup_db_at", now())
    # Only this library's: something the person put in the folder stays, as do the snapshots of another Harbour on the
    # same Google account.
    old = [f for f in found if SNAPSHOT.fullmatch(f["name"])
           and (f.get("appProperties") or {}).get("library", library) == library]
    for f in old[KEEP_SNAPSHOTS:]:
        try:
            gdrive.delete_own(f["id"])
        except gdrive.DriveError as e:
            log.warning("couldn't delete an old database snapshot: %s", e)
    return name


def snapshot_due() -> bool:
    last = kv_get("drive_backup_db_at")
    return not last or datetime.fromisoformat(last) < datetime.now(UTC) - SNAPSHOT_EVERY


def run(force_snapshot: bool = False) -> None:
    if not gdrive.can_backup():
        raise gdrive.DriveError("reconnect Google Drive to allow backups")
    f = folders()
    n, stopped = backup_files(f["files"])
    prune_deleted()
    if force_snapshot or snapshot_due():
        snapshot(f["database"])
    log.info("google drive backup: uploaded %d files", n)
    if stopped:
        raise stopped
    kv_set("drive_backup_at", now())


def status() -> dict:
    with connect() as c:
        total = c.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        done = c.execute("SELECT COUNT(*) FROM backups b JOIN files f ON f.id = b.file_id").fetchone()[0]
        running = c.execute(
            "SELECT 1 FROM jobs WHERE type = 'drive_backup' AND status IN ('pending', 'running')"
        ).fetchone() is not None
        # The latest with something to say: a new try that hasn't got anywhere yet doesn't hide why the last one failed.
        failed = c.execute(
            "SELECT error FROM jobs WHERE type = 'drive_backup' AND (status = 'done' OR error IS NOT NULL) "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return {
        "enabled": enabled(), "allowed": gdrive.can_backup(), "files_total": total, "files_backed_up": done,
        "last_backup": kv_get("drive_backup_at"), "last_snapshot": kv_get("drive_backup_db_at"), "running": running,
        "error": gdrive.explain(failed["error"])["text"] if failed and failed["error"] else None,
    }


def restore(force: bool = False) -> dict:
    """Replace the local database with the newest snapshot in Drive, then download any missing files.

    Run with the server stopped. Uses the Google connection in the current database, so connect
    Drive in a fresh install first.
    """
    f = folders(create=False)
    if not f or not f.get("database"):
        raise gdrive.DriveError("no Harbour backup found in this Google Drive")
    with connect() as c:
        local_items = c.execute("SELECT COUNT(*) FROM items WHERE source NOT IN ('drive', 'gmail')").fetchone()[0]
    if local_items and not force:
        raise RuntimeError(f"this install already has {local_items} items; pass --force to replace them")
    snaps = [s for s in gdrive.get_json(
        "/files", q=f"'{f['database']}' in parents and trashed = false", orderBy="createdTime desc",
        fields="files(id, name)", pageSize=100,
    )["files"] if SNAPSHOT.fullmatch(s["name"])]
    if not snaps:
        raise gdrive.DriveError("the backup folder has no database snapshot yet")
    with connect() as c:
        own = {r["key"]: r["value"] for k in SECRET_KEYS
               for r in c.execute("SELECT key, value FROM kv WHERE key GLOB ?", (k,))}
    db_path = get_settings().db_path
    staged = _download_snapshot(snaps[0]["id"], db_path)
    _keep_sign_ins(staged, own)
    _swap_in(staged, db_path)
    # Snapshots leave out the keyword index, which is rebuilt here so search works as soon as restore returns.
    init_db()
    keyword_reindex(None, {})
    restored, failed = _download_missing(db_path.parent)
    return {"snapshot": snaps[0]["name"], "files_downloaded": restored, "files_failed": failed}


def _download_snapshot(drive_id: str, db_path: Path) -> Path:
    """The snapshot, unpacked beside the database it will replace."""
    staged = db_path.with_suffix(".restoring")
    packed = db_path.with_suffix(".restoring.gz")
    # Through files on disk, so a large library's snapshot is never held in memory, packed or unpacked.
    try:
        gdrive.download_to(drive_id, packed, 2 * 1024**3)
        with gzip.open(packed) as src, open(staged, "wb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
    finally:
        packed.unlink(missing_ok=True)
    return staged


def _keep_sign_ins(staged: Path, own: dict[str, str]) -> None:
    """Snapshots hold no sign-ins or keys, so the restored database gets this install's."""
    with closing(sqlite3.connect(staged)) as conn:
        conn.executemany("INSERT OR REPLACE INTO kv (key, value) VALUES (?, ?)", list(own.items()))
        conn.execute("DELETE FROM kv WHERE key IN ('drive_backup_folders', 'gdrive_error')")
        # Other Google accounts were backed up without their sign-in, so Settings asks for it.
        extra = conn.execute("SELECT value FROM kv WHERE key = 'google_accounts'").fetchone()
        for account in json.loads(extra[0] if extra else "[]"):
            if f"gdrive_credentials@{account['id']}" not in own:
                conn.execute("INSERT OR REPLACE INTO kv (key, value) VALUES (?, ?)",
                             (f"gdrive_error@{account['id']}", f"Reconnect {account['email']} in Settings."))
        conn.commit()


def _swap_in(staged: Path, db_path: Path) -> None:
    """Put the restored database in place, keeping a copy of the one it replaces."""
    if db_path.exists():
        # Through SQLite rather than a file copy: the newest changes may still be in the write-ahead log.
        kept = db_path.with_suffix(".before-restore")
        kept.unlink(missing_ok=True)
        with closing(sqlite3.connect(db_path)) as src, closing(sqlite3.connect(kept)) as dst:
            src.backup(dst)
    for suffix in ("-wal", "-shm"):
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    staged.replace(db_path)


def _download_missing(scratch: Path) -> tuple[int, int]:
    """Bring back the backed-up files that aren't in storage. Returns how many came, and how many couldn't."""
    storage = get_storage()
    restored = failed = 0
    with connect() as c:
        rows = c.execute(
            "SELECT f.storage_key, f.filename, f.mime, b.drive_id FROM backups b JOIN files f ON f.id = b.file_id"
        ).fetchall()
        copies = {r["file_id"]: r["drive_id"] for r in c.execute("SELECT file_id, drive_id FROM backups")}
        others = [(copies[id_], kept.attached, dict(row)) for id_, kept, row in portable.files_outside(c)
                  if id_ in copies and kept.attached.read(row) is None]
    for drive_id, attached, row in others:
        try:
            with tempfile.TemporaryDirectory(dir=scratch) as tmp:
                gdrive.download_to(drive_id, Path(tmp) / "file", 10 * 1024**3)
                attached.fill(row, (Path(tmp) / "file").read_bytes())
        except gdrive.NotConnected:
            raise
        except Exception:
            log.exception("couldn't download the backup of a picture or attachment")
            failed += 1
        else:
            restored += 1
    for row in rows:
        if storage.exists(row["storage_key"]):
            continue
        # The database is already replaced, so one missing copy mustn't stop the other files coming back.
        try:
            with tempfile.TemporaryDirectory(dir=scratch) as tmp:
                path = Path(tmp) / "file"
                gdrive.download_to(row["drive_id"], path, 10 * 1024**3)
                with open(path, "rb") as f:
                    storage.put(row["storage_key"], f, row["mime"])
        except gdrive.NotConnected:
            raise
        except Exception:
            log.exception("couldn't download the backup of %s", row["filename"])
            failed += 1
        else:
            restored += 1
    return restored, failed
