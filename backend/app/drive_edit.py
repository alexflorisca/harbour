"""Working in Google Drive from Harbour: opening any file or folder the person can open there, the ones shared with
them included, and adding, renaming, moving, copying, sharing and trashing.

What changes in Drive is put in the index at once, rather than when the next sync hears of it.
"""

import re
import tempfile
from pathlib import Path

from . import drive_index, items, tenant
from .cached import Expiring
from .db import connect, kv_get, placeholders, transaction
from .importers import gdrive
from .importers.gdrive import FOLDER

# What is asked about a file shown on its own, beyond what the index keeps.
MORE = (f"{drive_index.FIELDS}, shared, owners(displayName, emailAddress, me), shortcutDetails(targetId, targetMimeType), "
        "capabilities(canEdit, canRename, canTrash, canShare, canCopy, canAddChildren, canMoveItemWithinDrive)")
SHORTCUT = "application/vnd.google-apps.shortcut"
SHARED = "shared"
LOOKED_SECONDS = 300
MAX_LISTED = 200
MAX_DEPTH = 12

# Files made in Office and the like, which only Google can lay out as pages: by what it turns each into.
_WORD, _EXCEL, _POINT = "application/msword", "application/vnd.ms-excel", "application/vnd.ms-powerpoint"
_OPEN = "application/vnd.openxmlformats-officedocument."
_ODF = "application/vnd.oasis.opendocument."
CONVERTED = {
    **dict.fromkeys((_WORD, f"{_OPEN}wordprocessingml.document", f"{_ODF}text", "application/rtf", "text/rtf"), drive_index.DOC),
    **dict.fromkeys((_EXCEL, f"{_OPEN}spreadsheetml.sheet", f"{_ODF}spreadsheet"), drive_index.SHEET),
    **dict.fromkeys((_POINT, f"{_OPEN}presentationml.presentation", f"{_ODF}presentation"), drive_index.SLIDES),
}


class NotAllowed(Exception):
    """Something the person or Harbour may not do in Drive, in words to show."""


RECONNECT = "Reconnect Google once in Settings, so Harbour may change files in your Drive."


# ---------- finding files ----------


def _looked() -> Expiring:
    return tenant.state("drive_looked", lambda: Expiring(LOOKED_SECONDS))


def look(drive_id: str, fresh: bool = False) -> dict | None:
    """A file or folder as Drive has it now, with the `account` that can open it, or None when none can. Shortcuts
    lead to what they stand for."""
    if not fresh and (kept := _looked().fresh(drive_id)):
        return kept
    row = drive_index.get_file(drive_id)
    accounts = gdrive.with_service("drive")
    if row and row["account"] in accounts:
        accounts = [row["account"]]
    failed = None if accounts else gdrive.NotConnected("Google Drive is not connected")
    for account in accounts:
        with gdrive.using(account):
            try:
                meta = gdrive.get_json(f"/files/{drive_id}", fields=MORE, supportsAllDrives="true")
            except gdrive.DriveError as e:
                if not _unknown(e):
                    failed = e
                continue
        target = (meta.get("shortcutDetails") or {}).get("targetId")
        if meta["mimeType"] == SHORTCUT and target and target != drive_id:
            return look(target, fresh)
        meta["account"] = account
        _looked().put(drive_id, meta)
        return meta
    if failed:
        raise failed
    return None


def _unknown(e: gdrive.DriveError) -> bool:
    """Drive says 404 for a file this account can't open."""
    return "API 404" in str(e)


def as_row(meta: dict) -> dict:
    """What the index would hold for a file, for one that isn't in it."""
    return {"id": meta["id"], "name": meta["name"], "mime": meta["mimeType"], "is_folder": int(meta["mimeType"] == FOLDER),
            "size": int(meta["size"]) if meta.get("size") else None, "modified_time": meta.get("modifiedTime"),
            "web_link": meta.get("webViewLink"), "account": meta["account"], "text_state": "none", "item_id": None}


def row_of(drive_id: str):
    """The file from the index, else from Drive; None when no connected account can open it."""
    if row := drive_index.get_file(drive_id):
        return row
    meta = look(drive_id)
    return as_row(meta) if meta else None


def _can(meta: dict) -> dict:
    can = meta.get("capabilities") or {}
    allowed = gdrive.can_edit(meta["account"])
    return {name: allowed and bool(can.get(key)) for name, key in (
        ("edit", "canEdit"), ("rename", "canRename"), ("move", "canMoveItemWithinDrive"), ("trash", "canTrash"),
        ("share", "canShare"), ("copy", "canCopy"), ("add", "canAddChildren"))}


def _owner(meta: dict) -> str | None:
    """Whose file it is, when it isn't the person's own."""
    other = next((o for o in meta.get("owners") or [] if not o.get("me")), None)
    return (other.get("displayName") or other.get("emailAddress")) if other and not meta.get("ownedByMe") else None


def info(drive_id: str, fresh: bool = False) -> dict | None:
    """A file or folder to show on its own, with what may be done to it."""
    meta = look(drive_id, fresh)
    if not meta:
        return None
    row = as_row(meta)
    with connect() as c:
        # Its item in Harbour, unless that is in the trash.
        item = c.execute("""SELECT f.item_id FROM drive_files f JOIN items i ON i.id = f.item_id
                            WHERE f.id = ? AND i.trashed_at IS NULL""", (row["id"],)).fetchone()
    return {**drive_index.drive_info(row), "is_folder": bool(row["is_folder"]), "item_id": item["item_id"] if item else None,
            "owner": _owner(meta), "shared": bool(meta.get("shared")), "trashed": bool(meta.get("trashed")),
            "can": _can(meta), "reconnect": not gdrive.can_edit(meta["account"]), "account": meta["account"] or "main"}


def _listed(query: str, order: str | None = None, search: bool = False) -> list[dict]:
    """Files in the Drive of the account in effect that Harbour doesn't index, as rows to show."""
    everywhere = {} if search or "sharedWithMe" in query else {"corpora": "allDrives"}
    found = gdrive.get_json("/files", q=query, fields=f"files({MORE})", pageSize=MAX_LISTED, spaces="drive",
                            supportsAllDrives="true", includeItemsFromAllDrives="true", **everywhere,
                            **({"orderBy": order} if order else {})).get("files", [])
    rows = []
    for f in found:
        shortcut = f.get("shortcutDetails") or {}
        if f["mimeType"] == SHORTCUT and shortcut.get("targetId"):
            f = {**f, "id": shortcut["targetId"], "mimeType": shortcut.get("targetMimeType") or "", "size": None}
        rows.append({"id": f["id"], "name": f["name"], "mime": f["mimeType"], "size": int(f["size"]) if f.get("size") else None,
                     "modified_time": f.get("modifiedTime"), "owner": _owner(f)})
    return rows


def _split(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Folders and files, each once."""
    rows = list({r["id"]: r for r in rows}.values())
    folders = [{"id": r["id"], "name": r["name"], "count": None} for r in rows if r["mime"] == FOLDER]
    return folders, [r for r in rows if r["mime"] != FOLDER]


NOTHING = {"transcribe": {"setting": None, "media": 0, "available": False}, "left_out": None, "items": []}
NOWHERE = {"edit": False, "rename": False, "move": False, "trash": False, "share": False, "copy": False, "add": False}
SHARED_FOLDER = {"id": SHARED, "name": "Shared with me"}


def shared_with_me() -> dict:
    """What other people shared, newest first, and the shared drives of every account."""
    rows, drives = [], []
    for account in gdrive.with_service("drive"):
        with gdrive.using(account):
            rows += _listed("sharedWithMe = true and trashed = false", "sharedWithMeTime desc")
            drives += [{"id": d["id"], "name": d["name"], "count": None}
                       for d in gdrive.get_json("/drives", pageSize=100, fields="drives(id, name)").get("drives", [])]
    folders, files = _split(rows)
    return {**NOTHING, "folder": SHARED_FOLDER, "path": [SHARED_FOLDER], "folders": drives + folders, "files": files,
            "can": NOWHERE, "reconnect": False}


def _path_above(meta: dict) -> list[dict]:
    """The folders down to this one, as far up as its account can see."""
    path, seen = [], set()
    while meta and meta["id"] not in seen and len(path) < MAX_DEPTH:
        seen.add(meta["id"])
        path.insert(0, {"id": meta["id"], "name": meta["name"]})
        parent = (meta.get("parents") or [None])[0]
        meta = look(parent) if parent else None
    return [SHARED_FOLDER, *path]


def browse(folder: str | None) -> dict:
    """A folder, from the index, or from Drive when it is someone else's."""
    if folder == SHARED:
        return shared_with_me()
    known = not folder or folder == "root" or folder in drive_index.other_roots() or folder == _root(gdrive.MAIN)
    if known or drive_index.get_file(folder):
        found = drive_index.browse(folder)
        account = drive_index.account_of(found["folder"]["id"]) if not known else _account_of_root(folder)
        allowed = account is not None and gdrive.can_edit(account)
        top = known
        can = {**dict.fromkeys(NOWHERE, allowed and not top), "add": allowed, "edit": False, "copy": False}
        return {**found, "files": [], "can": can, "reconnect": account is not None and not allowed,
                "account": account or "main"}
    meta = look(folder)
    if not meta or meta["mimeType"] != FOLDER:
        raise NotAllowed("None of your Google accounts can open this folder.")
    with gdrive.using(meta["account"]):
        folders, files = _split(_listed(f"'{_quoted(folder)}' in parents and trashed = false", "folder, name"))
    return {**NOTHING, "folder": {"id": meta["id"], "name": meta["name"]}, "path": _path_above(meta), "folders": folders,
            "files": files, "can": _can(meta), "reconnect": not gdrive.can_edit(meta["account"]),
            "account": meta["account"] or "main"}


def find(words: str) -> list[dict]:
    """Files other people shared that match, which the index doesn't hold."""
    rows = []
    for account in gdrive.with_service("drive"):
        with gdrive.using(account):
            rows += _listed(f"fullText contains '{_quoted(words)}' and not 'me' in owners and trashed = false", search=True)
    return list({r["id"]: r for r in rows}.values())[:30]


def _quoted(text: str) -> str:
    return text.replace("\\", "\\\\").replace("'", "\\'")


# ---------- where things go ----------


def _root(account: str) -> str | None:
    return kv_get(gdrive.key("drive_root", account))


def _account_of_root(folder: str | None) -> str | None:
    """The account whose Drive this is the top of. The very top is the main account's, or the first one ticked."""
    accounts = gdrive.with_service("drive")
    if folder and folder != "root":
        return next((a for a in accounts if _root(a) == folder), None)
    return accounts[0] if accounts else None


def _place(folder: str | None) -> tuple[str, str]:
    """The account and folder something new goes in, checked that it may."""
    account = _account_of_root(folder)
    if account is None and folder:
        meta = look(folder)
        if not meta:
            raise NotAllowed("None of your Google accounts can open this folder.")
        _allow(meta, "add", "You can't add to this folder.")
        return meta["account"], meta["id"]
    if account is None:
        raise gdrive.NotConnected("Google Drive is not connected")
    if not gdrive.can_edit(account):
        raise NotAllowed(RECONNECT)
    if root := _root(account):
        return account, root
    # By its real id, so moving a file that is already there isn't taken for a move from another folder.
    with gdrive.using(account):
        return account, gdrive.get_json("/files/root", fields="id")["id"]


def _allow(meta: dict, what: str, otherwise: str) -> None:
    if not gdrive.can_edit(meta["account"]):
        raise NotAllowed(RECONNECT)
    if not _can(meta)[what]:
        raise NotAllowed(otherwise)


def _found(drive_id: str, what: str, otherwise: str) -> dict:
    meta = look(drive_id, fresh=True)
    if not meta:
        raise NotAllowed("None of your Google accounts can open this file.")
    _allow(meta, what, otherwise)
    return meta


def _changed(meta: dict) -> dict:
    """Show a change at once: into the index, and into what was last looked up. Within `gdrive.using`."""
    meta["account"] = gdrive.current()
    if meta.get("capabilities"):
        _looked().put(meta["id"], meta)
    else:
        _looked().pop(meta["id"], None)
    drive_index.asked_names().pop(meta["id"], None)
    with transaction() as c:
        drive_index.upsert(c, meta)
    return meta


# ---------- changing things ----------


def new_folder(name: str, folder: str | None) -> dict:
    account, parent = _place(folder)
    with gdrive.using(account):
        meta = _changed(gdrive.send_json("POST", "/files", {"name": name, "mimeType": FOLDER, "parents": [parent]},
                                         fields=MORE))
    return info(meta["id"])


def upload(name: str, data: Path, mime: str, folder: str | None) -> dict:
    account, parent = _place(folder)
    with gdrive.using(account):
        new = gdrive.upload(name, data, mime, parent, {})
        meta = _changed(gdrive.get_json(f"/files/{new}", fields=MORE, supportsAllDrives="true"))
    return info(meta["id"])


def rename(drive_id: str, name: str) -> dict:
    """The name as given, with the file's own ending kept if it was left off."""
    meta = _found(drive_id, "rename", "You can't rename this file.")
    name = with_ending(name, meta["name"], meta["mimeType"])
    with gdrive.using(meta["account"]):
        _changed(gdrive.send_json("PATCH", f"/files/{meta['id']}", {"name": name}, fields=MORE))
    return info(meta["id"])


ENDING = re.compile(r"\.[A-Za-z0-9]{1,5}$")


def with_ending(name: str, was: str, mime: str) -> str:
    name = " ".join(name.split())
    ending = "" if drive_index.is_native(mime) else "".join(ENDING.findall(was))
    return name if not ending or name.lower().endswith(ending.lower()) else name + ending


def move(drive_ids: list[str], folder: str) -> dict[str, str]:
    """Move files to a folder. Returns the folder each one moved was in, where that's known, for putting it back."""
    account, parent = _place(folder)
    metas = [_found(d, "move", "This file can only be moved by the person who owns it.") for d in dict.fromkeys(drive_ids)]
    if any(m["account"] != account for m in metas):
        raise NotAllowed("Files can't be moved from one Google account's Drive to another's.")
    above = {p["id"] for p in browse(folder)["path"]} | {parent}
    if any(m["id"] in above for m in metas):
        raise NotAllowed("A folder can't be moved into itself.")
    were = {}
    with gdrive.using(account):
        for meta in metas:
            was = [p for p in meta.get("parents") or [] if p != parent]
            if was or not meta.get("parents"):
                _changed(gdrive.send_json("PATCH", f"/files/{meta['id']}", {}, fields=MORE, addParents=parent,
                                          **({"removeParents": ",".join(was)} if was else {})))
                if was:
                    were[meta["id"]] = was[0]
    return were


def copy(drive_id: str) -> dict:
    """A copy beside the file, or at the top of the person's Drive when that is someone else's folder."""
    meta = _found(drive_id, "copy", "The owner doesn't let this file be copied.")
    name = with_ending(f"{ENDING.sub('', meta['name']) if not drive_index.is_native(meta['mimeType']) else meta['name']} (copy)",
                       meta["name"], meta["mimeType"])
    with gdrive.using(meta["account"]):
        body = {"name": name, **({} if meta.get("ownedByMe") else {"parents": [_root(meta["account"]) or "root"]})}
        made = _changed(gdrive.send_json("POST", f"/files/{meta['id']}/copy", body, fields=MORE))
    return info(made["id"])


def trash_folder(drive_id: str, trashed: bool) -> None:
    """Move a folder, with everything in it, to Drive's trash or back. Files go through Harbour's own trash (`push`)."""
    meta = _found(drive_id, "trash", "This can only be moved to the trash by the person who owns it.")
    with gdrive.using(meta["account"]):
        now = gdrive.send_json("PATCH", f"/files/{meta['id']}", {"trashed": trashed}, fields=MORE)
        _looked().pop(meta["id"], None)
        if trashed:
            # Out of its folder, but not forgotten until the next sync hears of it: undone before then, everything in
            # it still has its tags and notebooks.
            with transaction() as c:
                c.execute("UPDATE drive_files SET parent_id = 'trashed' WHERE id = ?", (meta["id"],))
            return
        known = drive_index.get_file(meta["id"]) is not None
        _changed(now)
        if not known:
            from .scheduler import queue_once

            queue_once("drive_sync", {"full": True})


# ---------- what is renamed or trashed in Harbour ----------


def push_later(item_ids: list[str], name: bool = False) -> None:
    """Have Drive follow what was just done to these items in Harbour: moving them to the trash or back, or with
    `name` the person's new title. Others than Drive files are passed over, as are files Harbour may only read."""
    editable = {a for a in gdrive.with_service("drive") if gdrive.can_edit(a)}
    if not editable:
        return
    with transaction() as c:
        for r in c.execute(f"""SELECT f.id, f.account, i.trashed_at FROM drive_files f JOIN items i ON i.id = f.item_id
                               WHERE f.item_id IN ({placeholders(item_ids)})""", item_ids).fetchall():
            if r["account"] not in editable:
                continue
            asked = {"name": True} if name else {"trash": r["trashed_at"] is not None}
            # What was asked last is what counts: an earlier ask still waiting must not be carried out after it.
            c.execute("""DELETE FROM jobs WHERE type = 'drive_push' AND status = 'pending'
                         AND json_extract(payload, '$.drive_id') = ? AND coalesce(json_extract(payload, '$.name'), 0) = ?""",
                      (r["id"], int(name)))
            items.enqueue(c, "drive_push", None, {"drive_id": r["id"], "account": r["account"], **asked}, priority=5)


def push(drive_id: str, name: bool = False, trash: bool = False) -> None:
    """Make the file in Drive as its item in Harbour: in the trash or not, or with `name` called the same. `trash` is
    whether the person asked for the trash."""
    with connect() as c:
        row = c.execute("""SELECT f.name, f.mime, f.item_id, i.title, i.trashed_at FROM drive_files f
                           LEFT JOIN items i ON i.id = f.item_id WHERE f.id = ?""", (drive_id,)).fetchone()
    if not row:
        return
    if row["title"] is None and not trash:
        # Harbour has let go of the file some other way, such as its folder being left out. That says nothing about Drive.
        return
    # Without an item it was deleted for good in Harbour before its turn came, from the trash.
    trashed = row["title"] is None or row["trashed_at"] is not None
    change: dict = {}
    try:
        now = gdrive.get_json(f"/files/{drive_id}", fields=MORE, supportsAllDrives="true")
        if not name and bool(now.get("trashed")) != trashed:
            change["trashed"] = trashed
        # Only a title the person gave: one written for them, to be easier to find, leaves the file's name alone.
        if name and not trashed and row["title"].strip() and row["title"] != drive_index.title_for(now["name"], row["mime"]):
            change["name"] = with_ending(row["title"], now["name"], row["mime"])
        if change:
            _changed(gdrive.send_json("PATCH", f"/files/{drive_id}", change, fields=MORE))
    except gdrive.DriveError as e:
        if not _unknown(e):
            raise
        # Deleted in Drive meanwhile, so there is nothing left to bring back.
        with transaction() as c:
            drive_index.remove(c, drive_id)


# ---------- sharing ----------

ROLES = ("reader", "commenter", "writer")
PERSON = "id, type, role, emailAddress, displayName, domain"


def sharing(drive_id: str) -> dict:
    """Who can open a file, and whether anyone with its link can."""
    meta = look(drive_id)
    if not meta:
        raise NotAllowed("None of your Google accounts can open this file.")
    _allow(meta, "share", "Only people who can edit this file can see or change who has it.")
    with gdrive.using(meta["account"]):
        found = gdrive.get_json(f"/files/{meta['id']}/permissions", fields=f"permissions({PERSON})", pageSize=100,
                                supportsAllDrives="true").get("permissions", [])
    link = next((p for p in found if p["type"] == "anyone"), None)
    return {
        "link": link["role"] if link else None, "web_link": meta.get("webViewLink"),
        "people": [{"id": p["id"], "role": p["role"], "name": p.get("displayName") or p.get("domain") or "",
                    "email": p.get("emailAddress") or ""} for p in found if p["type"] != "anyone"],
    }


def share(drive_id: str, email: str, role: str, message: str = "") -> dict:
    """Give someone a file. Google emails them its link."""
    meta = _found(drive_id, "share", "You can't share this file.")
    with gdrive.using(meta["account"]):
        gdrive.send_json("POST", f"/files/{meta['id']}/permissions", {"type": "user", "role": role, "emailAddress": email},
                         sendNotificationEmail="true", **({"emailMessage": message} if message else {}))
    return sharing(meta["id"])


def set_role(drive_id: str, permission_id: str, role: str | None) -> dict:
    """Change what someone may do with a file, or take it from them."""
    meta = _found(drive_id, "share", "You can't change who has this file.")
    path = f"/files/{meta['id']}/permissions/{permission_id}"
    with gdrive.using(meta["account"]):
        gdrive.send_json("PATCH", path, {"role": role}) if role else gdrive.send_json("DELETE", path)
    return sharing(meta["id"])


def set_link(drive_id: str, role: str | None) -> dict:
    """Let anyone with the link open a file, or stop that."""
    meta = _found(drive_id, "share", "You can't change who has this file.")
    path = f"/files/{meta['id']}/permissions"
    with gdrive.using(meta["account"]):
        had = [p for p in gdrive.get_json(path, fields=f"permissions({PERSON})", pageSize=100,
                                          supportsAllDrives="true").get("permissions", []) if p["type"] == "anyone"]
        if role and had:
            gdrive.send_json("PATCH", f"{path}/{had[0]['id']}", {"role": role})
        elif role:
            gdrive.send_json("POST", path, {"type": "anyone", "role": role, "allowFileDiscovery": False})
        else:
            for p in had:
                gdrive.send_json("DELETE", f"{path}/{p['id']}")
    return sharing(meta["id"])


# ---------- files as pages ----------

KEPT_PDFS = 40


def has_pages(mime: str) -> bool:
    return mime == "application/pdf" or mime in drive_index.NATIVE_VIEW or mime in CONVERTED


def pdf(row, version: str | None = None) -> tuple[Path, str]:
    """The file as a PDF on this computer, and its version. Asks Drive which version is current unless told which to
    show. The last few are kept, as each page is asked for on its own. Within `gdrive.using`."""
    cache = tenant.data_dir() / "drive-pdfs"
    cache.mkdir(exist_ok=True)
    if version and (path := cache / f"{row['id']}-{version}.pdf").exists():
        return path, version
    modified = gdrive.get_json(f"/files/{row['id']}", fields="modifiedTime", supportsAllDrives="true").get("modifiedTime")
    version = re.sub(r"\W", "", modified or "") or "0"
    path = cache / f"{row['id']}-{version}.pdf"
    if path.exists():
        path.touch()
        return path, version
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        made = Path(tmp) / "file.pdf"
        if row["mime"] == "application/pdf":
            gdrive.download_to(row["id"], made, drive_index.MAX_DOWNLOAD)
        elif row["mime"] in CONVERTED:
            made.write_bytes(_laid_out(row))
        else:
            made.write_bytes(gdrive.export(row["id"], "application/pdf"))
        made.replace(path)
    kept = sorted(cache.glob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in [p for p in kept if p != path and (p.name.startswith(f"{row['id']}-") or p in kept[KEPT_PDFS:])]:
        old.unlink(missing_ok=True)
    return path, version


def _laid_out(row) -> bytes:
    """An Office file as PDF. Google lays it out through a copy in its own format, deleted straight after."""
    if not gdrive.can_edit():
        raise NotAllowed(RECONNECT)
    made = gdrive.send_json("POST", f"/files/{row['id']}/copy", {
        "name": f"Harbour preview of {row['name']}", "mimeType": CONVERTED[row["mime"]], "parents": ["root"],
        "appProperties": {"recall": "preview"}}, fields="id")["id"]
    try:
        return gdrive.export(made, "application/pdf")
    finally:
        gdrive.delete_own(made)
