"""Google Drive: browsing and opening its files, which folders to leave out, and the backup kept there."""

import shutil
import tempfile
from pathlib import Path as FilePath
from typing import Annotated, Literal

from fastapi import File, Form, HTTPException, Path, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from .. import drive_backup, drive_edit, drive_index
from ..importers import gdrive
from ..modules import Module, Routes
from ..scheduler import queue_once
from ..web import file_headers
from ..worker import worker
from .common import LeaveOut, check_sizes, upload_file
from .files import page_image

routes = Routes()


@routes.delete("/api/integrations/gdrive", status_code=204)
def gdrive_disconnect(forget: bool = False):
    gdrive.disconnect()
    if forget:
        drive_index.forget()


def _require_drive():
    if not gdrive.with_service("drive") and not gdrive.connected():
        raise HTTPException(400, "Google Drive is not connected")


@routes.get("/api/drive/status")
def drive_status():
    """The main account's Drive, its backup, and how each account's Drive is going under `accounts`."""
    found = []
    for account in gdrive.with_service("drive"):
        with gdrive.using(account):
            found.append({**drive_index.status(), "account": account or "main", "email": gdrive.email_of()})
    return {
        "configured": gdrive.configured(), "connected": bool(found) or gdrive.connected(),
        "error": gdrive.last_error(), "index": drive_index.status(), "accounts": found,
        "backup": drive_backup.status(),
    }


@routes.post("/api/drive/sync", status_code=202)
def drive_sync(full: bool = False):
    _require_drive()
    for account in gdrive.with_service("drive"):
        with gdrive.using(account):
            queue_once("drive_sync", {"full": full})
    worker.wake()
    return {"queued": True}


@routes.get("/api/drive/browse")
def drive_browse(folder: str | None = None):
    """A folder of any connected account, "shared" for what others shared, or the top of the Drive."""
    return drive_edit.browse(folder)


@routes.get("/api/drive/find")
def drive_find(q: str = Query(min_length=1, max_length=200)):
    """Files other people shared that match, which Harbour's own search doesn't cover."""
    _require_drive()
    return drive_edit.find(q)


@routes.get("/api/drive/names")
def drive_names(id: list[Annotated[str, Field(pattern=r"^[\w-]{10,200}$")]] = Query(max_length=50)):
    """What the files behind these ids are called, so a link can show its file's name."""
    return drive_index.names(id)


def _drive_row(drive_id: str):
    """A file from the index, or one someone shared that a connected account can open."""
    row = drive_edit.row_of(drive_id)
    if not row or row["is_folder"]:
        raise HTTPException(404, "not found")
    return row


@routes.get("/api/drive/files/{drive_id}/content")
def drive_content(drive_id: str, request: Request, download: bool = False):
    """Stream a Drive file through Harbour, passing Range through so audio and video can seek."""
    _require_drive()
    row = _drive_row(drive_id)
    with gdrive.using(row["account"]):
        return _drive_content(row, drive_id, request, download)


def _drive_content(row, drive_id: str, request: Request, download: bool):
    if drive_index.is_native(row["mime"]):
        if row["mime"] not in drive_index.NATIVE_VIEW:
            raise HTTPException(415, "this kind of Google file can't be previewed")
        data = gdrive.export(drive_id, "application/pdf")
        media_type, headers = file_headers(row["name"] + ".pdf", "application/pdf", download)
        return Response(data, media_type=media_type, headers={**headers, "Cache-Control": "private, max-age=300"})
    try:
        upstream = gdrive.open_media(drive_id, request.headers.get("range"))
    except gdrive.DriveError as e:
        raise HTTPException(416 if "416" in str(e) else 502, str(e)) from e
    media_type, safe_headers = file_headers(row["name"], row["mime"], download)
    headers = {"Accept-Ranges": "bytes", **safe_headers, "Cache-Control": "private, max-age=300"}
    for h in ("Content-Length", "Content-Range"):
        if h in upstream.headers:
            headers[h] = upstream.headers[h]

    def body():
        try:
            yield from upstream.iter_content(1024 * 256)
        finally:
            upstream.close()

    return StreamingResponse(body(), status_code=upstream.status_code, media_type=media_type, headers=headers)


@routes.get("/api/drive/files/{drive_id}/thumbnail")
def drive_thumbnail(drive_id: str):
    _require_drive()
    row = _drive_row(drive_id)
    try:
        with gdrive.using(row["account"]):
            data = drive_index.thumbnail(row)
    except gdrive.DriveError:
        data = None
    if not data:
        raise HTTPException(404, "no thumbnail")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


DriveId = Annotated[str, Path(pattern=r"^[\w-]{1,200}$")]


@routes.get("/api/drive/files/{drive_id}/pdf")
def drive_pdf(drive_id: DriveId):
    """The file laid out as pages, for kinds a browser can't show, such as Word files."""
    row = _paged(drive_id)
    with gdrive.using(row["account"]):
        path, _ = drive_edit.pdf(row)
    media_type, headers = file_headers(row["name"] + ".pdf", "application/pdf", download=False)
    return FileResponse(path, media_type=media_type, headers={**headers, "Cache-Control": "private, no-cache"})


@routes.get("/api/drive/files/{drive_id}/pages")
def drive_page_count(drive_id: DriveId):
    """For browsers with no PDF viewer (Android), which show pages as pictures. `version` goes back with each page."""
    row = _paged(drive_id)
    with gdrive.using(row["account"]):
        path, version = drive_edit.pdf(row)
    with _open_pdf(path) as doc:
        return {"count": doc.page_count, "version": version}


@routes.get("/api/drive/files/{drive_id}/pages/{page}")
def drive_page(drive_id: DriveId, page: int, width: int = Query(1080, ge=200, le=2400),
               v: str | None = Query(None, pattern=r"^\w{1,40}$")):
    row = _paged(drive_id)
    with gdrive.using(row["account"]):
        path, _ = drive_edit.pdf(row, v)
    with _open_pdf(path) as doc:
        return page_image(doc, page, width)


def _paged(drive_id: str):
    _require_drive()
    row = _drive_row(drive_id)
    if not drive_edit.has_pages(row["mime"]):
        raise HTTPException(415, "this kind of file has no pages to show")
    return row


def _open_pdf(path: FilePath):
    import pymupdf

    try:
        return pymupdf.open(path, filetype="pdf")
    except (pymupdf.FileDataError, pymupdf.EmptyFileError):
        raise HTTPException(422, "This PDF is damaged and can't be shown.") from None


# ---------- working in Drive ----------


@routes.get("/api/drive/files/{drive_id}")
def drive_file(drive_id: DriveId):
    """A file or folder of any connected account, shared ones included, and what may be done to it."""
    _require_drive()
    found = drive_edit.info(drive_id)
    if not found:
        raise HTTPException(404, "None of your Google accounts can open this file.")
    return found


Name = Annotated[str, Field(min_length=1, max_length=250, pattern=r"\S")]


class NewFolder(BaseModel):
    name: Name
    folder: str | None = None


@routes.post("/api/drive/folders", status_code=201)
def drive_new_folder(body: NewFolder):
    return drive_edit.new_folder(body.name.strip(), body.folder)


@routes.post("/api/drive/upload", status_code=201)
def drive_upload(files: list[UploadFile] = File(...), folder: str | None = Form(None)):
    """Put files straight into a Drive folder."""
    check_sizes(files)
    added = []
    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            source, path = upload_file(f), FilePath(tmp) / "file"
            with open(path, "wb") as out:
                shutil.copyfileobj(source, out)
            added.append(drive_edit.upload(f.filename or "Untitled", path, f.content_type or "application/octet-stream", folder))
    return added


class Rename(BaseModel):
    name: Name


@routes.put("/api/drive/files/{drive_id}/name")
def drive_rename(drive_id: DriveId, body: Rename):
    return drive_edit.rename(drive_id, body.name)


class Move(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=200)
    folder: str


@routes.post("/api/drive/move")
def drive_move(body: Move):
    return {"were": drive_edit.move(body.ids, body.folder)}


@routes.post("/api/drive/files/{drive_id}/copy", status_code=201)
def drive_copy(drive_id: DriveId):
    return drive_edit.copy(drive_id)


class Trashed(BaseModel):
    trashed: bool


@routes.put("/api/drive/folders/{folder_id}/trashed", status_code=204)
def drive_trash_folder(folder_id: Annotated[str, Path(pattern=r"^[\w-]{1,200}$")], body: Trashed):
    drive_edit.trash_folder(folder_id, body.trashed)
    worker.wake()


Role = Literal["reader", "commenter", "writer"]


class ShareWith(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)
    role: Role
    message: str = Field(default="", max_length=2000)


class NewRole(BaseModel):
    # None takes the file from them.
    role: Role | None


@routes.get("/api/drive/files/{drive_id}/sharing")
def drive_sharing(drive_id: DriveId):
    return drive_edit.sharing(drive_id)


@routes.post("/api/drive/files/{drive_id}/sharing")
def drive_share(drive_id: DriveId, body: ShareWith):
    return drive_edit.share(drive_id, body.email, body.role, body.message.strip())


@routes.put("/api/drive/files/{drive_id}/sharing/link")
def drive_share_link(drive_id: DriveId, body: NewRole):
    return drive_edit.set_link(drive_id, body.role)


@routes.put("/api/drive/files/{drive_id}/sharing/people/{permission_id}")
def drive_share_role(drive_id: DriveId, permission_id: DriveId, body: NewRole):
    """Change what someone may do with a file; no role takes it from them."""
    return drive_edit.set_role(drive_id, permission_id, body.role)


class TranscribeSettings(BaseModel):
    enabled: bool


@routes.put("/api/drive/folders/{folder_id}/transcribe")
def drive_transcribe(folder_id: str, body: TranscribeSettings):
    """Opt a Drive folder, and everything under it, in or out of transcribing its videos and audio."""
    n = drive_index.set_transcribe(folder_id, body.enabled)
    worker.wake()
    return {"affected": n}


@routes.put("/api/drive/folders/{folder_id}/left-out")
def drive_leave_out(folder_id: str, body: LeaveOut):
    """Leave a Drive folder, and everything under it, out of Harbour, or bring it back."""
    _require_drive()
    with gdrive.using(drive_index.account_of(folder_id)):
        n = drive_index.leave_out(folder_id, body.left_out)
        if not body.left_out:
            queue_once("drive_sync", {"full": True})
    worker.wake()
    return {"dropped": n}


class BackupSettings(BaseModel):
    enabled: bool


@routes.put("/api/drive/backup")
def drive_backup_settings(body: BackupSettings):
    _require_drive()
    if body.enabled and not gdrive.can_backup():
        raise HTTPException(400, "reconnect Google Drive so Harbour may create its backup folder")
    drive_backup.set_enabled(body.enabled)
    if body.enabled:
        queue_once("drive_backup")
        worker.wake()
    return drive_backup.status()


@routes.post("/api/drive/backup/run", status_code=202)
def drive_backup_now():
    _require_drive()
    if not gdrive.can_backup():
        raise HTTPException(400, "reconnect Google Drive so Harbour may create its backup folder")
    queue_once("drive_backup", {"snapshot": True})
    worker.wake()
    return {"queued": True}


module = Module(name="drive", routes=routes)
