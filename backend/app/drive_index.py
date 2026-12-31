"""Index Google Drive locally: metadata for every file, plus searchable text where it can be had.

Drive files stay in Drive. Each one gets a linked item (source 'drive') so it shows up in search,
and its bytes are fetched from Drive only when it is opened or when its text is extracted.
"""

import json
import logging
import re
import sqlite3
import tempfile
from pathlib import Path

from . import items, listing, renames, tenant
from .cached import Expiring
from .db import after_commit, connect, kv_get, kv_set, now, placeholders, transaction
from .extract import extract, transcribe_source, transcription_available
from .importers import gdrive

log = logging.getLogger(__name__)

FIELDS = ("id, name, mimeType, parents, size, createdTime, modifiedTime, webViewLink, trashed, ownedByMe, "
          "appProperties")
MAX_DOWNLOAD = 150 * 1024 * 1024
MAX_TEXT = 1_000_000
TEXT_PRIORITY = -10
# Transcription takes minutes per file, so it waits behind all other Drive text.
TRANSCRIBE_PRIORITY = -20

DOC = "application/vnd.google-apps.document"
SHEET = "application/vnd.google-apps.spreadsheet"
SLIDES = "application/vnd.google-apps.presentation"
NATIVE_TEXT = {DOC: "text/plain", SHEET: "text/csv", SLIDES: "text/plain"}
# Google-native files have no bytes of their own; they are viewed as an exported PDF.
NATIVE_VIEW = {DOC, SHEET, SLIDES, "application/vnd.google-apps.drawing"}
OFFICE_TEXT = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/json", "application/xml",
}


def is_native(mime: str) -> bool:
    return mime.startswith("application/vnd.google-apps.")


def has_text(mime: str) -> bool:
    """Whether text can be pulled out of this kind of file. Audio and video are indexed by name only."""
    return (
        mime in NATIVE_TEXT or mime == "application/pdf" or mime in OFFICE_TEXT
        or mime.startswith("image/") or mime.startswith("text/")
    )


def is_media(mime: str) -> bool:
    return mime.startswith("audio/") or mime.startswith("video/")


# ---------- transcription opt-in, per folder ----------

SUBTREE = """WITH RECURSIVE sub(id) AS (
                 SELECT ? UNION ALL
                 SELECT f.id FROM drive_files f JOIN sub ON f.parent_id = sub.id WHERE f.is_folder = 1)"""
MEDIA = "(mime LIKE 'audio/%' OR mime LIKE 'video/%')"


def transcribe_folders() -> set[str]:
    return set(json.loads(kv_get("drive_transcribe_folders") or "[]"))


def _resolve(folder_id: str | None) -> str | None:
    return kv_get(gdrive.key("drive_root")) if not folder_id or folder_id == "root" else folder_id


def transcribe_setting(c: sqlite3.Connection, folder_id: str | None, folders: set[str] | None = None) -> str | None:
    """'on' if this folder is opted in, 'inherited' if a folder above it is, else None."""
    return _setting(c, folder_id, transcribe_folders() if folders is None else folders)


def _setting(c: sqlite3.Connection, folder_id: str | None, folders: set[str]) -> str | None:
    if not folders:
        return None
    folder_id = _resolve(folder_id)
    if folder_id in folders:
        return "on"
    ancestors = [p["id"] for p in folder_path(c, folder_id)[:-1]] + [kv_get(gdrive.key("drive_root"))]
    return "inherited" if any(a in folders for a in ancestors) else None


def wants_text(c: sqlite3.Connection, mime: str, parent_id: str | None) -> bool:
    if has_text(mime):
        return True
    return is_media(mime) and transcription_available() and transcribe_setting(c, parent_id) is not None


def set_transcribe(folder_id: str, enabled: bool) -> int:
    """Opt a folder and everything under it in or out of transcription. Returns the files affected."""
    folder_id = _resolve(folder_id)
    folders = transcribe_folders()
    folders.add(folder_id) if enabled else folders.discard(folder_id)
    kv_set("drive_transcribe_folders", json.dumps(sorted(folders)))
    with transaction() as c:
        rows = c.execute(
            f"""{SUBTREE} SELECT id, item_id, parent_id, text_state FROM drive_files
                WHERE parent_id IN sub AND is_folder = 0 AND item_id IS NOT NULL AND {MEDIA}""", (folder_id,),
        ).fetchall()
        n = 0
        for r in rows:
            wanted = transcribe_setting(c, r["parent_id"], folders) is not None
            if wanted and r["text_state"] in ("none", "failed"):
                c.execute("UPDATE drive_files SET text_state = 'pending' WHERE id = ?", (r["id"],))
                items.enqueue(c, "drive_text", r["item_id"], priority=TRANSCRIBE_PRIORITY)
                n += 1
            elif not wanted and r["text_state"] == "pending":
                c.execute("UPDATE drive_files SET text_state = 'none' WHERE id = ?", (r["id"],))
                c.execute("DELETE FROM jobs WHERE type = 'drive_text' AND item_id = ? AND status = 'pending'",
                          (r["item_id"],))
                n += 1
    return n


def kind_for(mime: str) -> str:
    return "audio" if mime.startswith("audio/") else "document"


def title_for(name: str, mime: str) -> str:
    if is_native(mime) or not re.search(r"\.[A-Za-z0-9]{1,5}$", name):
        return name
    return items.title_from_filename(name)


def _skip(f: dict) -> bool:
    # Harbour's own backup copies would otherwise be indexed a second time.
    return (
        f.get("trashed") or not f.get("ownedByMe", True)
        or (f.get("appProperties") or {}).get("recall") in ("backup", "preview")
        or f["mimeType"] == "application/vnd.google-apps.shortcut"
    )


# ---------- folders left out of Harbour ----------


def left_out_folders() -> set[str]:
    return set(json.loads(kv_get("drive_skip_folders") or "[]"))


def left_out_setting(c: sqlite3.Connection, folder_id: str | None) -> str | None:
    """'on' if this folder is left out, 'inherited' if a folder above it is, else None."""
    return _setting(c, folder_id, left_out_folders())


def leave_out(folder_id: str, skip: bool) -> int:
    """Leave a folder and everything under it out of Harbour, or bring it back. Leaving out drops its files now;
    bringing back needs a full sync to list them again. Returns the files dropped."""
    folder_id = _resolve(folder_id)
    folders = left_out_folders()
    folders.add(folder_id) if skip else folders.discard(folder_id)
    kv_set("drive_skip_folders", json.dumps(sorted(folders)) if folders else None)
    if not skip:
        return 0
    with transaction() as c:
        ids = [r["id"] for r in c.execute(
            f"{SUBTREE} SELECT id FROM drive_files WHERE parent_id IN sub AND is_folder = 0", (folder_id,))]
        for drive_id in ids:
            remove(c, drive_id)
    return len(ids)


# ---------- applying Drive metadata ----------


def in_trash(c: sqlite3.Connection, drive_id: str) -> bool:
    """Whether the file is in Harbour's trash, from where it can still be brought back."""
    return c.execute("""SELECT 1 FROM drive_files f JOIN items i ON i.id = f.item_id
                        WHERE f.id = ? AND i.trashed_at IS NOT NULL""", (drive_id,)).fetchone() is not None


def upsert(c: sqlite3.Connection, f: dict) -> None:
    if f.get("trashed") and in_trash(c, f["id"]):
        return
    if _skip(f):
        remove(c, f["id"])
        return
    mime = f["mimeType"]
    is_folder = mime == gdrive.FOLDER
    parent = (f.get("parents") or [None])[0]
    # Folders are kept even when left out, so the folder can still be opened to bring it back.
    if not is_folder and _setting(c, parent, left_out_folders()):
        remove(c, f["id"])
        return
    old = c.execute("SELECT * FROM drive_files WHERE id = ?", (f["id"],)).fetchone()
    c.execute(
        """INSERT INTO drive_files (id, name, mime, parent_id, is_folder, size, created_time, modified_time, web_link,
               account)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET name = excluded.name, mime = excluded.mime, parent_id = excluded.parent_id,
               size = excluded.size, modified_time = excluded.modified_time, web_link = excluded.web_link,
               account = excluded.account""",
        (f["id"], f["name"], mime, parent, int(is_folder), int(f["size"]) if f.get("size") else None,
         f.get("createdTime"), f.get("modifiedTime"), f.get("webViewLink"), gdrive.current()),
    )
    if is_folder:
        return

    item_id = old["item_id"] if old else None
    if item_id and not c.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
        item_id = None
    if not item_id:
        # A file imported in full earlier is already searchable as a local copy.
        if c.execute("SELECT 1 FROM items WHERE source = 'gdrive' AND source_ref = ?", (f["id"],)).fetchone():
            c.execute("UPDATE drive_files SET text_state = 'imported' WHERE id = ?", (f["id"],))
            return
        item_id = items.create_item(
            c, kind=kind_for(mime), title=title_for(f["name"], mime), title_is_auto=True, source="drive",
            source_ref=f["id"], created_at=f.get("createdTime"), updated_at=f.get("modifiedTime"),
        )
        c.execute("UPDATE drive_files SET item_id = ? WHERE id = ?", (item_id, f["id"]))
    elif old["name"] != f["name"]:
        c.execute(
            # A title of the person's own stays; one that is the file's name follows it.
            "UPDATE items SET title = ? WHERE id = ? AND title = ?",
            (title_for(f["name"], mime), item_id, title_for(old["name"], old["mime"])),
        )
        items.reindex(c, item_id)
        after_commit(c, renames.follow)
    # Only when it differs: a full scan passes over every file, and a write each would mark the library changed.
    c.execute("UPDATE items SET updated_at = ? WHERE id = ? AND updated_at IS NOT ?",
              (f.get("modifiedTime") or now(), item_id, f.get("modifiedTime") or now()))

    changed = not old or old["modified_time"] != f.get("modifiedTime") or old["item_id"] != item_id
    state = old["text_state"] if old else "none"
    if wants_text(c, mime, parent):
        # A recording moved into an opted-in folder hasn't changed, but now wants a transcript.
        if changed or state == "none":
            c.execute("UPDATE drive_files SET text_state = 'pending' WHERE id = ?", (f["id"],))
            items.enqueue(c, "drive_text", item_id, priority=TRANSCRIBE_PRIORITY if is_media(mime) else TEXT_PRIORITY)
    elif state != "done" or changed:
        c.execute("UPDATE drive_files SET text_state = 'none' WHERE id = ?", (f["id"],))


def remove(c: sqlite3.Connection, drive_id: str) -> None:
    row = c.execute("SELECT id, is_folder, item_id FROM drive_files WHERE id = ?", (drive_id,)).fetchone()
    if not row:
        return
    if row["is_folder"]:
        # Drive doesn't always report each child of a trashed folder separately.
        for child in c.execute("SELECT id FROM drive_files WHERE parent_id = ?", (drive_id,)).fetchall():
            remove(c, child["id"])
    if row["item_id"]:
        items.unindex(c, row["item_id"])
        c.execute("DELETE FROM items WHERE id = ? AND source = 'drive'", (row["item_id"],))
    c.execute("DELETE FROM drive_files WHERE id = ?", (drive_id,))


# ---------- sync ----------

STALE_TOKEN = re.compile(r"API (?:400|404|410)\b")


def full_scan() -> int:
    start_token = gdrive.get_json("/changes/startPageToken", supportsAllDrives="true")["startPageToken"]
    kv_set(gdrive.key("drive_root"), gdrive.get_json("/files/root", fields="id")["id"])
    with connect() as c:
        before = [r["id"] for r in c.execute("SELECT id FROM drive_files WHERE account = ?", (gdrive.current(),))]
    seen: set[str] = set()
    for page in gdrive.paginate(
        "/files", "files", q="trashed = false and 'me' in owners", fields=f"nextPageToken, files({FIELDS})",
        # Newest first: reading text is queued in this order, so on a first import recent files are searchable soonest.
        pageSize=1000, spaces="drive", orderBy="modifiedTime desc",
    ):
        with transaction() as c:
            _still_on(c)
            for f in page:
                upsert(c, f)
                seen.add(f["id"])
        kv_set(gdrive.key("drive_scan_count"), str(len(seen)))
    with transaction() as c:
        _still_on(c)
        # One added while the scan ran may have come too late to be listed.
        stale = [i for i in before if i not in seen and not in_trash(c, i)]
        for drive_id in stale:
            remove(c, drive_id)
    # A file listed before the folders above it couldn't be placed under a left-out folder then.
    for folder_id in left_out_folders():
        leave_out(folder_id, True)
    kv_set(gdrive.key("drive_page_token"), start_token)
    return len(seen)


def apply_changes(token: str) -> int:
    count = 0
    while token:
        page = gdrive.get_json(
            "/changes", pageToken=token, pageSize=1000, includeRemoved="true", spaces="drive",
            fields=f"nextPageToken, newStartPageToken, changes(fileId, removed, file({FIELDS}))",
        )
        with transaction() as c:
            _still_on(c)
            for change in page.get("changes", []):
                if change.get("removed") or not change.get("file"):
                    remove(c, change["fileId"])
                else:
                    upsert(c, change["file"])
                count += 1
        if page.get("newStartPageToken"):
            kv_set(gdrive.key("drive_page_token"), page["newStartPageToken"])
            break
        token = page["nextPageToken"]
        kv_set(gdrive.key("drive_page_token"), token)
    return count


class Stopped(Exception):
    """Drive was unticked while a sync was running."""


def _still_on(c: sqlite3.Connection) -> None:
    """Checked inside each page's transaction, so a page is never saved after Drive was unticked: unticking writes
    its setting before it forgets, and the two can't interleave with a page being saved."""
    if not gdrive.service_on("drive"):
        raise Stopped


def sync(full: bool = False) -> None:
    if not gdrive.service_on("drive"):
        return
    try:
        _sync(full)
    except Stopped:
        # Whatever this run saved before it noticed is dropped too, and ticking Drive again reads it afresh.
        forget()
        return
    except gdrive.DriveError as e:
        kv_set(gdrive.key("drive_error"), json.dumps(gdrive.explain(str(e))))
        raise
    kv_set(gdrive.key("drive_error"), None)


def _sync(full: bool) -> None:
    kv_set(gdrive.key("drive_sync_started"), now())
    token = None if full else kv_get(gdrive.key("drive_page_token"))
    try:
        if token:
            log.info("google drive: applied %d changes", apply_changes(token))
    except gdrive.DriveError as e:
        # Drive forgets change tokens after a while: start again from a full scan rather than fail forever.
        if not STALE_TOKEN.search(str(e)):
            raise
        log.info("google drive: the saved change token is no longer valid; scanning everything")
        token = None
    if not token:
        log.info("google drive: indexed %d files", full_scan())
    kv_set(gdrive.key("drive_last_sync"), now())


FORGET_BATCH = 500


def forget() -> None:
    """Drop the Drive index of the Google account in effect, for when it is disconnected or unticked. A few hundred
    files per transaction, so a large Drive doesn't hold up other saves for long."""
    account = gdrive.current()
    with transaction() as c:
        c.execute("""DELETE FROM jobs WHERE type = 'drive_sync' AND status = 'pending'
                     AND coalesce(json_extract(payload, '$.account'), '') = ?""", (account,))
    while True:
        with transaction() as c:
            rows = c.execute("SELECT id, item_id FROM drive_files WHERE account = ? LIMIT ?",
                             (account, FORGET_BATCH)).fetchall()
            for r in rows:
                if r["item_id"]:
                    items.unindex(c, r["item_id"])
                    c.execute("DELETE FROM items WHERE id = ? AND source = 'drive'", (r["item_id"],))
                    c.execute("DELETE FROM jobs WHERE type = 'drive_text' AND item_id = ? AND status = 'pending'",
                              (r["item_id"],))
            c.executemany("DELETE FROM drive_files WHERE id = ?", [(r["id"],) for r in rows])
        if len(rows) < FORGET_BATCH:
            break
    for key in ("drive_page_token", "drive_last_sync", "drive_root", "drive_scan_count", "drive_error"):
        kv_set(gdrive.key(key), None)


# ---------- text ----------


def file_for_item(item_id: str):
    with connect() as c:
        return c.execute("SELECT * FROM drive_files WHERE item_id = ?", (item_id,)).fetchone()


def get_file(drive_id: str):
    with connect() as c:
        return c.execute("SELECT * FROM drive_files WHERE id = ?", (drive_id,)).fetchone()


# How long a file that no connected account can open is left before Drive is asked about it again.
UNKNOWN_NAME_SECONDS = 24 * 3600


def asked_names() -> Expiring:
    """What Drive said the files that aren't in the index are called."""
    return tenant.state("drive_names", lambda: Expiring(UNKNOWN_NAME_SECONDS))


def names(drive_ids: list[str]) -> dict[str, dict | None]:
    """The name and type of each file, for showing links to it: from the index, else from Drive, since a link may lead
    to a file someone shared. None is a file no connected account can open; one Drive couldn't be asked about just
    now is left out."""
    with connect() as c:
        found: dict[str, dict | None] = {r["id"]: {"name": r["name"], "mime": r["mime"]} for r in c.execute(
            f"SELECT id, name, mime FROM drive_files WHERE id IN ({placeholders(drive_ids)})", drive_ids)}
    asked = asked_names()
    for drive_id in dict.fromkeys(drive_ids):
        if drive_id in found:
            continue
        # Kept in a dictionary, so an answer of "nobody can open it" differs from no answer.
        kept = asked.fresh(drive_id)
        if kept is None:
            try:
                kept = {"file": _ask_name(drive_id)}
            except gdrive.DriveError as e:
                log.info("Couldn't look up a Drive file's name: %s", e)
                continue
            asked.put(drive_id, kept)
        found[drive_id] = kept["file"]
    return found


def _ask_name(drive_id: str) -> dict | None:
    """The file as the first connected account that can open it sees it. Raises when an account couldn't be asked and
    no other knows the file."""
    accounts = gdrive.with_service("drive")
    failed = None if accounts else gdrive.NotConnected("Google Drive is not connected")
    for account in accounts:
        with gdrive.using(account):
            try:
                meta = gdrive.get_json(f"/files/{drive_id}", fields="name, mimeType", supportsAllDrives="true")
                return {"name": meta["name"], "mime": meta["mimeType"]}
            except gdrive.DriveError as e:
                if isinstance(e, gdrive.NotConnected) or gdrive.is_transient(e):
                    failed = e
    if failed:
        raise failed
    return None


def fetch_text(row) -> tuple[str, str]:
    """Plain text for search, and Markdown for display where Drive can provide it."""
    mime = row["mime"]
    if mime in NATIVE_TEXT:
        text = gdrive.export(row["id"], NATIVE_TEXT[mime]).decode("utf-8", "replace")
        markdown = ""
        if mime == DOC:
            try:
                markdown = gdrive.export(row["id"], "text/markdown").decode("utf-8", "replace")
            except gdrive.DriveError:
                pass
        return text, markdown
    if is_media(mime):
        url, headers = gdrive.media_source(row["id"])
        return transcribe_source(url, headers), ""
    if (row["size"] or 0) > MAX_DOWNLOAD:
        return "", ""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "file"
        gdrive.download_to(row["id"], path, MAX_DOWNLOAD)
        return extract(path, row["name"], mime).text, ""


def account_of(drive_id: str) -> str:
    """Which Google account a file or folder came from."""
    row = get_file(drive_id)
    return row["account"] if row else gdrive.current()


def extract_text(item_id: str, force: bool = False) -> None:
    row = file_for_item(item_id)
    if not row:
        return
    with gdrive.using(row["account"]):
        _extract_text(row, item_id, force)


def _extract_text(row, item_id: str, force: bool) -> None:
    with connect() as c:
        if not wants_text(c, row["mime"], row["parent_id"]):
            return
    if row["text_state"] == "done" and row["text_modified"] == row["modified_time"] and not force:
        return
    try:
        text, markdown = fetch_text(row)
    except Exception as e:
        # An outage, rate limit or lost connection leaves the file waiting, and the job is tried again later.
        if gdrive.is_transient(e) or isinstance(e, gdrive.NotConnected):
            raise
        # Anything else is about the file (deleted since it was queued, unreadable) and retrying won't change it.
        log.info("drive: couldn't read text from %s: %s", row["name"], e)
        with transaction() as c:
            c.execute("UPDATE drive_files SET text_state = 'failed' WHERE id = ?", (row["id"],))
        return
    with transaction() as c:
        # Drive unticked while the file was being read: its index is gone, and so is this text.
        if not c.execute("SELECT 1 FROM drive_files WHERE id = ?", (row["id"],)).fetchone():
            return
        c.execute(
            "UPDATE items SET extracted_text = packtext(?), extracted_markdown = ? WHERE id = ?",
            (text[:MAX_TEXT].strip(), markdown[:MAX_TEXT], item_id),
        )
        c.execute("UPDATE drive_files SET text_state = 'done', text_modified = ? WHERE id = ?",
                  (row["modified_time"], row["id"]))
        items.reindex(c, item_id)
        item = c.execute("SELECT title, title_is_auto FROM items WHERE id = ?", (item_id,)).fetchone()
        from .titles import needs_title, titles_available

        if text.strip() and titles_available() and needs_title(item["title"], bool(item["title_is_auto"])):
            items.enqueue(c, "title", item_id, priority=TEXT_PRIORITY)


# ---------- browsing ----------


def drive_info(row) -> dict:
    return {
        "id": row["id"], "name": row["name"], "mime": row["mime"], "size": row["size"],
        "modified_time": row["modified_time"], "web_link": row["web_link"], "text_state": row["text_state"],
        "native": is_native(row["mime"]),
    }


def folder_path(c: sqlite3.Connection, folder_id: str | None) -> list[dict]:
    path, seen = [], set()
    while folder_id and folder_id not in seen:
        seen.add(folder_id)
        row = c.execute("SELECT id, name, parent_id FROM drive_files WHERE id = ? AND is_folder = 1", (folder_id,)).fetchone()
        if not row:
            break
        path.insert(0, {"id": row["id"], "name": row["name"]})
        folder_id = row["parent_id"]
    return path


def other_roots() -> dict[str, str]:
    """The top folder of each other Google account's Drive, by id, with what to call it."""
    found = {}
    for account in gdrive.with_service("drive"):
        root = kv_get(gdrive.key("drive_root", account))
        if account and root:
            found[root] = f"Drive of {gdrive.email_of(account)}"
    return found


def browse(folder: str | None) -> dict:
    # The main account's Drive is the top level, with each other account's Drive as a folder in it. If the main
    # account's Drive is unticked, the top level holds only those.
    root = kv_get(gdrive.key("drive_root", gdrive.MAIN)) if gdrive.service_on("drive", gdrive.MAIN) else None
    others = other_roots()
    folder_id = folder if folder and folder != "root" else root
    with connect() as c:
        folders = [dict(r) for r in c.execute(
            """SELECT f.id, f.name, (SELECT COUNT(*) FROM drive_files k WHERE k.parent_id = f.id) AS count
               FROM drive_files f WHERE f.parent_id = ? AND f.is_folder = 1 ORDER BY f.name COLLATE NOCASE""",
            (folder_id,))] if folder_id else []
        if folder_id == root:
            folders = [{"id": r, "name": name, "count": c.execute(
                "SELECT COUNT(*) FROM drive_files WHERE parent_id = ?", (r,)).fetchone()[0]}
                for r, name in others.items()] + folders
        file_ids = [r["item_id"] for r in c.execute(
            """SELECT f.item_id FROM drive_files f JOIN items i ON i.id = f.item_id
               WHERE f.parent_id = ? AND f.is_folder = 0 AND i.trashed_at IS NULL
               ORDER BY f.name COLLATE NOCASE""", (folder_id,))]
        top = folder_id == root or folder_id in others
        path = [] if folder_id == root else [{"id": folder_id, "name": others[folder_id]}] if folder_id in others \
            else folder_path(c, folder_id)
        # A folder in another account's Drive leads back up through that Drive.
        if path and path[0]["id"] not in others and (account := account_of(path[0]["id"])):
            other_root = kv_get(gdrive.key("drive_root", account))
            if other_root in others:
                path.insert(0, {"id": other_root, "name": others[other_root]})
        media = c.execute(
            f"{SUBTREE} SELECT COUNT(*) FROM drive_files WHERE parent_id IN sub AND is_folder = 0 AND {MEDIA}",
            (folder_id,),
        ).fetchone()[0]
        transcribe = {"setting": transcribe_setting(c, folder_id), "media": media,
                      "available": transcription_available()}
        left_out = left_out_setting(c, folder_id) if not top else None
    return {
        "transcribe": transcribe, "left_out": left_out,
        "folder": {"id": folder_id or "root",
                   "name": path[-1]["name"] if path else "My Drive"},
        "path": path, "folders": folders, "items": listing.list_by_ids(file_ids),
    }


def status() -> dict:
    """How reading the Drive of the account in effect is going."""
    account = gdrive.current()
    with connect() as c:
        row = c.execute(
            """SELECT COUNT(*) AS files,
                      SUM(text_state = 'done') AS text_done,
                      SUM(text_state = 'pending') AS text_pending,
                      SUM(text_state = 'failed') AS text_failed,
                      SUM(text_state IN ('none', 'imported')) AS name_only,
                      SUM(text_state = 'pending' AND (mime LIKE 'audio/%' OR mime LIKE 'video/%')) AS media_pending,
                      SUM(text_state = 'done' AND (mime LIKE 'audio/%' OR mime LIKE 'video/%')) AS media_done
               FROM drive_files WHERE is_folder = 0 AND account = ?""", (account,)
        ).fetchone()
        folders = c.execute("SELECT COUNT(*) FROM drive_files WHERE is_folder = 1 AND account = ?",
                            (account,)).fetchone()[0]
        syncing = c.execute(
            """SELECT 1 FROM jobs WHERE type = 'drive_sync' AND status IN ('pending', 'running')
               AND coalesce(json_extract(payload, '$.account'), '') = ?""", (account,)
        ).fetchone() is not None
    return {
        "files": row["files"] or 0, "folders": folders, "text_done": row["text_done"] or 0,
        "text_pending": row["text_pending"] or 0, "text_failed": row["text_failed"] or 0,
        "name_only": row["name_only"] or 0, "media_pending": row["media_pending"] or 0,
        "media_done": row["media_done"] or 0, "transcribe_folders": len(transcribe_folders()), "syncing": syncing,
        "scanned": int(kv_get(gdrive.key("drive_scan_count")) or 0), "last_sync": kv_get(gdrive.key("drive_last_sync")),
        "indexed": kv_get(gdrive.key("drive_page_token")) is not None, "error": json.loads(kv_get(gdrive.key("drive_error")) or "null"),
    }


def thumbnail(row) -> bytes | None:
    drive_id = row["id"]
    cache = tenant.data_dir() / "drive-thumbs"
    cache.mkdir(exist_ok=True)
    stamp = re.sub(r"\W", "", row["modified_time"] or "")
    path = cache / f"{drive_id}-{stamp}.jpg"
    if path.exists():
        return path.read_bytes() or None
    meta = gdrive.get_json(f"/files/{drive_id}", fields="thumbnailLink, hasThumbnail", supportsAllDrives="true")
    data = b""
    if meta.get("thumbnailLink"):
        link = re.sub(r"=s\d+$", "=s400", meta["thumbnailLink"])
        try:
            data = gdrive.call("GET", link, timeout=30).content
        except gdrive.DriveError as e:
            # Only a definite "no" is remembered; a busy or signed-out Google is asked again next time.
            if isinstance(e, gdrive.NotConnected) or gdrive.is_transient(e):
                raise
            data = b""
    # An empty file remembers that there is no thumbnail, so Drive isn't asked again.
    for old in cache.glob(f"{drive_id}-*.jpg"):
        old.unlink(missing_ok=True)
    path.write_bytes(data)
    return data or None
