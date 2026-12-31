"""Files: adding them to an item, opening them, and showing PDFs and pictures."""

import itertools
import logging
import re
import secrets
from functools import lru_cache

import httpx
from fastapi import File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from .. import items, tenant
from ..db import connect, transaction
from ..importers import notes
from ..modules import Module, Routes
from ..pictures import open_picture
from ..search.query import parse
from ..storage import StorageUnavailable, get_storage
from ..web import file_headers
from ..worker import worker
from .common import check_sizes, upload_file

routes = Routes()


MAX_PAGE_HEIGHT = 4000


@routes.post("/api/items/{item_id}/attachments")
def add_attachments(item_id: str, files: list[UploadFile] = File(...)):
    items.get_item(item_id)
    check_sizes(files)
    stored = _attach(item_id, [(f.filename or "file", upload_file(f), f.content_type) for f in files])
    return [{"id": s.id, "filename": f.filename, "mime": s.mime, "url": f"/api/files/{s.id}/content"}
            for s, f in zip(stored, files)]


class PictureUrlIn(BaseModel):
    url: str = Field(max_length=4000)


@routes.post("/api/items/{item_id}/attachments/from-url")
def add_picture_from_url(item_id: str, body: PictureUrlIn):
    """Keep a copy of a picture pasted from a web page, so the note doesn't depend on that site staying up or
    tell it when the note is opened. Only pictures, downloaded with the same checks as a web clip."""
    from .. import clipper

    items.get_item(item_id)
    try:
        final_url, data, mime = clipper.fetch(body.url)
    except clipper.ClipError as e:
        raise HTTPException(422, str(e)) from None
    except httpx.InvalidURL:
        raise HTTPException(422, "that isn't a valid web address") from None
    except httpx.HTTPError as e:
        raise HTTPException(502, f"couldn't download the picture: {e}") from None
    if mime not in PASTED_PICTURES:
        raise HTTPException(415, "that address isn't a picture")
    [stored] = _attach(item_id, [(clipper.filename_for(final_url, mime), data, mime)])
    return {"id": stored.id, "mime": stored.mime, "url": f"/api/files/{stored.id}/content"}


PASTED_PICTURES = {"image/jpeg", "image/png", "image/gif", "image/webp", "image/avif"}


def _attach(item_id: str, files: list[tuple]) -> list[items.StoredFile]:
    """Store files with an item and queue their text to be read. Each file is (name, data, mime)."""
    stored: list[items.StoredFile] = []
    recorded = False
    try:
        for name, data, mime in files:
            stored.append(items.put_file(item_id, name, data, mime))
        with transaction() as c:
            for s in stored:
                items.record_file(c, s)
            c.execute("UPDATE items SET status = 'processing' WHERE id = ?", (item_id,))
            items.reindex(c, item_id)
            items.enqueue(c, "process", item_id, priority=items.PRIORITY_EXTRACT)
        recorded = True
    finally:
        if not recorded:
            for s in stored:
                s.discard()
    worker.wake()
    return stored


@routes.delete("/api/files/{file_id}", status_code=204)
def remove_attachment(file_id: str):
    items.remove_file(file_id)


@routes.post("/api/upload", status_code=201)
def upload(
    files: list[UploadFile] = File(...), notebook_id: str | None = Form(None), tags: str = Form(""),
):
    tag_list = [t for t in (s.strip() for s in tags.split(",")) if t]
    check_sizes(files)
    ids = []
    for f in files:
        name, data = f.filename or "upload", upload_file(f)
        # A Markdown file becomes a note that can be edited, as it does in an import.
        if name.lower().endswith(notes.MARKDOWN) and (note := notes.text_note(name, data.read(notes.MAX_NOTE_BYTES + 1))):
            with transaction() as c:
                ids.append(items.create_item(c, kind="note", notebook_id=notebook_id or None, source="upload",
                                             **{**note.fields(), "tags": [*tag_list, *note.tags]}))
            continue
        data.seek(0)
        ids.append(items.ingest_file(name, data, f.content_type, notebook_id=notebook_id or None, tags=tag_list))
    worker.wake()
    return {"ids": ids}


@routes.get("/api/files/{file_id}/content")
def file_content(file_id: str, download: bool = False):
    row = _file_row(file_id)
    media_type, headers = file_headers(row["filename"], row["mime"], download)
    path = get_storage().local_path(row["storage_key"])
    if path:
        if not path.is_file():
            raise HTTPException(404, "file missing from storage")
        # Answers Range requests, which audio and video players need to seek.
        return FileResponse(path, media_type=media_type, headers={**headers, "Cache-Control": "private, max-age=86400"})
    chunks = get_storage().open(row["storage_key"])
    # Read the first chunk now, so a missing file is a 404 rather than an empty 200 cut off mid-response.
    try:
        first = next(chunks, b"")
    except FileNotFoundError:
        raise HTTPException(404, "file missing from storage") from None
    except StorageUnavailable:
        logging.getLogger(__name__).exception("couldn't read %s", file_id)
        raise HTTPException(503, "File storage isn't answering. Try again shortly.", {"Retry-After": "30"}) from None
    return StreamingResponse(
        itertools.chain([first], chunks), media_type=media_type,
        headers={**headers, "Content-Length": str(row["size"]), "Cache-Control": "private, max-age=86400"},
    )


def _file_row(file_id: str):
    with connect() as c:
        row = c.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    if not row:
        raise HTTPException(404, "not found")
    return row


@lru_cache(maxsize=4)
def _cached_pdf_bytes(storage_key: str) -> bytes:
    return get_storage().read(storage_key)


def _pdf_bytes(storage_key: str, size: int) -> bytes:
    # A viewer requests every page of a scan at once; read the file from storage once, not per page. Large ones
    # aren't kept, so four of them can't hold gigabytes of memory for good.
    return _cached_pdf_bytes(storage_key) if size <= 50 * 1024 * 1024 else get_storage().read(storage_key)


def _open_pdf(file_id: str):
    row = _file_row(file_id)
    if row["mime"] != "application/pdf":
        raise HTTPException(400, "not a PDF")
    import pymupdf

    # A local file is opened in place, so a large scan's pages are read as needed rather than all for each page.
    if path := get_storage().local_path(row["storage_key"]):
        if not path.is_file():
            raise HTTPException(404, "the stored file is missing")
        source = {"filename": path}
    else:
        try:
            source = {"stream": _pdf_bytes(row["storage_key"], row["size"])}
        except FileNotFoundError:
            raise HTTPException(404, "the stored file is missing")
    try:
        return pymupdf.open(**source, filetype="pdf")
    except (pymupdf.FileDataError, pymupdf.EmptyFileError):
        raise HTTPException(422, "This PDF is damaged and can't be shown.")


@routes.get("/api/files/{file_id}/pages")
def pdf_page_count(file_id: str):
    """For clients without a built-in PDF viewer (Android), which show pages as images instead."""
    with _open_pdf(file_id) as doc:
        return {"count": doc.page_count}


@lru_cache(maxsize=16)
def _pdf_page_texts(library: str, file_id: str) -> tuple[str, ...]:
    """Each page's text, lowercased. Kept for the last few PDFs, since a file's content never changes; by library, so
    one person's never answers for another."""
    with _open_pdf(file_id) as doc:
        return tuple(page.get_text().lower() for page in doc)


@routes.get("/api/files/{file_id}/find")
def pdf_find(file_id: str, q: str):
    """Pages of a PDF (from 1) where the search words appear: those with every word, or failing that those with the
    most of them. Lets a long document open at the page that matched."""

    words = {w for w in re.findall(r"\w{2,}", parse(q).text.lower())}
    if not words:
        return {"pages": []}
    patterns = [re.compile(rf"(?<!\w){re.escape(w)}") for w in words]
    counts = []
    for number, text in enumerate(_pdf_page_texts(tenant.key(), file_id), start=1):
        if found := sum(1 for p in patterns if p.search(text)):
            counts.append((number, found))
    best = max((n for _, n in counts), default=0)
    return {"pages": [number for number, n in counts if n == best][:100]}


THUMB_SIZE = 320


@routes.get("/api/files/{file_id}/thumbnail")
def file_thumbnail(file_id: str):
    """A small JPEG of an image or a PDF's first page, for the item list, which would otherwise load a full-size
    photo or render the page again for every row. Made once and kept, since a file's content never changes."""
    row = _file_row(file_id)
    path = items.thumb_path(file_id)
    if not path.exists():
        pdf = row["mime"] == "application/pdf"
        data = b""
        if pdf or row["mime"].startswith("image/"):
            # A read failure may pass (storage not mounted yet, S3 down), so it isn't remembered; a file that can't
            # be decoded never will, so that is.
            try:
                raw = _pdf_bytes(row["storage_key"], row["size"]) if pdf else get_storage().read(row["storage_key"])
            except FileNotFoundError:
                raise HTTPException(404, "the stored file is missing") from None
            except Exception as e:
                logging.getLogger(__name__).warning("couldn't read %s for a thumbnail: %s", row["filename"], e)
                raise HTTPException(503, "storage is unavailable") from None
            try:
                data = _make_thumb(raw, pdf)
            except MemoryError:
                raise
            except Exception as e:
                logging.getLogger(__name__).warning("no thumbnail for %s: %s", row["filename"], e)
        path.parent.mkdir(exist_ok=True)
        tmp = path.with_name(f"{file_id}.{secrets.token_hex(4)}.tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        with connect() as c:
            # The item may have been deleted, thumbnail and all, while this one was being made.
            if not c.execute("SELECT 1 FROM files WHERE id = ?", (file_id,)).fetchone():
                path.unlink(missing_ok=True)
                raise HTTPException(404, "not found")
    if not path.stat().st_size:
        raise HTTPException(415, "no thumbnail for this file")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=604800"})


def _make_thumb(raw: bytes, pdf: bool) -> bytes:
    import io

    if pdf:
        import pymupdf

        with pymupdf.open(stream=raw, filetype="pdf") as doc:
            p = doc[0]
            zoom = min(THUMB_SIZE / p.rect.width, 2 * THUMB_SIZE / p.rect.height)
            return p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("jpg", jpg_quality=80)
    from PIL import Image, ImageOps

    img = open_picture(raw)
    img.draft("RGB", (THUMB_SIZE, THUMB_SIZE))
    img = ImageOps.exif_transpose(img)
    img.thumbnail((THUMB_SIZE, 2 * THUMB_SIZE))
    if img.mode in ("RGBA", "LA", "P", "PA"):
        # JPEG has no transparency; on white, like the list's own background, rather than black.
        img = img.convert("RGBA")
        img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img)
    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=80)
    return out.getvalue()


def page_image(doc, page: int, width: int) -> Response:
    """One page of an open PDF as a picture."""
    import pymupdf

    if not 0 <= page < doc.page_count:
        raise HTTPException(404, "no such page")
    p = doc[page]
    # A very tall, thin page would otherwise render to an enormous bitmap.
    zoom = min(width / p.rect.width, MAX_PAGE_HEIGHT / p.rect.height)
    pix = p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    data = pix.tobytes("jpg", jpg_quality=80)
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=604800"})


@routes.get("/api/files/{file_id}/pages/{page}")
def pdf_page_image(file_id: str, page: int, width: int = Query(1080, ge=200, le=2400)):
    with _open_pdf(file_id) as doc:
        return page_image(doc, page, width)


module = Module(name="files", routes=routes)
