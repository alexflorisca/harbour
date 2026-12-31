"""The library itself: items, their history and what they connect to, and getting things in and out."""

import logging
import shutil
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import ai, autofile, connections, drive_edit, items, listing, markdown_io, modules, offline, private, receipts, tenant
from .. import organise as organise_ai
from .. import worker as worker_module
from ..config import get_settings
from ..db import connect, new_id, transaction
from ..embeddings import wake as embeddings_wake
from ..importers import evernote
from ..importers import run as imports
from ..importers.archive import Refused
from ..modules import Module, Routes
from ..web import NEW_ID
from ..scheduler import queue_once
from ..search.history import record_open
from ..search.query import parse
from ..worker import worker

routes = Routes()


def start_library() -> None:
    """Bring a library up to date when the server starts, or when someone signs in for the first time."""
    modules.start_library()
    with transaction() as c:
        receipts.receipts_notebook(c)
    queue_once("embed_backfill")
    queue_once("vocab_backfill")
    queue_once("keyword_reindex")
    queue_once("body_text_refresh")
    queue_once("mentions_recorded")
    queue_once("evernote_clips_refresh", priority=-1)
    queue_once("title_backfill")
    queue_once("entities_backfill")
    queue_once("contacts_sync", priority=-1)
    queue_once("email_dates_refresh")
    queue_once("receipts_refresh")
    queue_once("gmail_attachments_backfill")
    autofile.start_point()


class NoteIn(BaseModel):
    id: str | None = Field(default=None, pattern=NEW_ID)
    title: str = ""
    body_html: str = ""
    # Written as Markdown instead, by an app without an editor.
    markdown: str = Field("", max_length=2_000_000)
    # The Markdown is an answer from Ask, which may not load pictures or link off-site.
    answer: bool = False
    notebook_id: str | None = None
    tags: list[str] = []


class ItemPatch(BaseModel):
    title: str | None = None
    body_html: str | None = None
    notebook_id: str | None = None
    pinned: bool | None = None
    summary: str | None = None
    # An emoji shown before the title; '' removes it.
    icon: str | None = None
    tags: list[str] | None = None
    # The body_version the new body_html was edited from. Omitted, the save always wins.
    base_version: str | None = None


@routes.post("/api/search/warm", status_code=204)
def warm_search():
    from .. import rerank

    embeddings_wake()
    rerank.wake()
    listing.wake()


class OpenedIn(BaseModel):
    q: str = Field(max_length=500)
    item_id: str = Field(max_length=64)


@routes.post("/api/search/opened", status_code=204)
def search_opened(body: OpenedIn):
    """A result was opened from a search: it ranks higher for that search from now on."""
    record_open(body.q, body.item_id)


@routes.get("/api/search/records")
def search_records(q: str = Query(..., max_length=500)):
    """Calendar events, tasks, contacts and module records (transactions, plants...) that match a search. A search
    narrowed by notebook, tag or type is about notes, so it finds none."""
    from .. import records

    parsed = parse(q)
    if parsed.has_filters or not parsed.text.strip():
        return []
    keep = ("kind", "id", "title", "date", "link", "score")
    found = [r for r in records.find(parsed.text, most=24, per_kind=4, by_date=True) if records.prominent(r)]
    return [{k: r.get(k) for k in keep} for r in found[:12]]


@routes.get("/api/items")
def list_items(
    q: str | None = None, kind: str | None = None, notebook_id: str | None = None, tag: str | None = None,
    trashed: bool = False, pinned: bool | None = None, source: str | None = None, limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0), semantic: bool | None = None, sort: str | None = None,
):
    return listing.list_items(q=q, kind=kind, notebook_id=notebook_id, tag=tag, trashed=trashed, pinned=pinned,
                            source=source, limit=limit, offset=offset, semantic=semantic, sort=sort, latest_mail=True)


@routes.post("/api/items", status_code=201)
def create_note(body: NoteIn):
    written = markdown_io.answer_to_html if body.answer else markdown_io.to_html
    with transaction() as c:
        if body.id and c.execute("SELECT 1 FROM items WHERE id = ?", (body.id,)).fetchone():
            return items.get_item(body.id)
        item_id = items.create_item(c, kind="note", title=body.title,
                                    body_html=body.body_html or written(body.markdown, line_breaks=True),
                                    notebook_id=body.notebook_id, tags=body.tags, item_id=body.id)
    item = items.get_item(item_id)
    worker_module.note_saved(item)
    return item


class OfflineIn(BaseModel):
    # The version of each note the device already has, by id.
    have: dict[str, str] = Field(default={}, max_length=5000)


@routes.post("/api/offline/notes")
def offline_notes(body: OfflineIn):
    """The notes a device keeps to read with no connection. A POST for the length of what it sends; nothing changes."""
    return offline.notes(body.have)


@routes.get("/api/items/edited")
def recently_edited(limit: int = Query(5, ge=1, le=50)):
    return items.recently_edited(limit)


@routes.get("/api/items/{item_id}")
def get_item(item_id: str):
    return items.get_item(item_id)


@routes.get("/api/items/{item_id}/markdown")
def item_as_markdown(item_id: str):
    """What an item says, for an app that shows Markdown: its own words, then what was read from its files."""
    item = items.get_item(item_id)
    if item["email"] and item["email"].get("body"):
        return {"title": item["title"], "markdown": item["email"]["body"]}
    parts = [markdown_io.to_markdown(item["body_html"]) if item["body_html"] else "",
             item["extracted_markdown"] or item["extracted_text"]]
    return {"title": item["title"], "markdown": "\n\n".join(p.strip() for p in parts if p and p.strip())}


@routes.patch("/api/items/{item_id}")
def patch_item(item_id: str, body: ItemPatch):
    # null means "no notebook" for notebook_id; for the other fields it means nothing to change.
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None or k == "notebook_id"}
    base_version = changes.pop("base_version", None)
    if "notebook_id" in changes and changes["notebook_id"] == "":
        changes["notebook_id"] = None
    if "icon" in changes:
        # One emoji (a few code points with skin tones and joiners), never a sentence.
        icon = changes["icon"].strip()
        if len(icon) > 16:
            raise HTTPException(422, "An icon is a single emoji")
        changes["icon"] = icon
    # Given a new name by the person, a Drive file is called that in Drive too; one sent back as it was isn't.
    renamed = changes.get("title", "") != "" and changes["title"] != items.title_of(item_id)
    item = items.update_item(item_id, changes, base_version=base_version)
    # The save has landed: a failure in what follows from it mustn't be reported as an unsaved note.
    try:
        if "body_html" in changes and "receipt" in item["tags"]:
            receipts.refresh_reminders(item_id)
        worker_module.note_saved(item)
        if renamed and item["source"] == "drive":
            drive_edit.push_later([item_id], name=True)
    except Exception:
        logging.getLogger(__name__).exception("after saving %s", item_id)
    return item


@routes.delete("/api/items/{item_id}", status_code=204)
def delete_item(item_id: str, permanent: bool = False):
    if permanent:
        try:
            items.delete_item(item_id)
        except items.NotInTrash:
            raise HTTPException(409, "This isn't in the trash any more, so it wasn't deleted.") from None
    else:
        items.trash_item(item_id)
        drive_edit.push_later([item_id])


@routes.post("/api/items/{item_id}/discard-if-empty")
def discard_if_empty(item_id: str):
    """Called when a note is left: one with nothing in it is deleted rather than kept as an empty note."""
    return {"discarded": items.discard_if_empty(item_id)}


class BulkIn(BaseModel):
    ids: list[str] = Field(max_length=5000)
    action: str
    notebook_id: str | None = None
    tag: str | None = None


@routes.post("/api/items/bulk")
def bulk_items(body: BulkIn):
    try:
        count = items.bulk(body.ids, body.action, body.notebook_id or None, body.tag)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    if body.action in ("trash", "restore"):
        drive_edit.push_later(body.ids)
    return {"count": count}


@routes.post("/api/items/{item_id}/restore", status_code=204)
def restore_item(item_id: str):
    items.restore_item(item_id)
    drive_edit.push_later([item_id])


@routes.delete("/api/trash", status_code=204)
def empty_trash():
    items.empty_trash()


@routes.post("/api/items/{item_id}/organise", status_code=202)
def organise(item_id: str):
    if not ai.available():
        raise HTTPException(400, "AI is not configured; set ANTHROPIC_API_KEY")
    with transaction() as c:
        items.enqueue(c, "organise", item_id)
    worker.wake()
    return {"queued": True}


@routes.post("/api/items/{item_id}/summarise")
def summarise(item_id: str):
    """Write a summary of the item as it reads now, replacing any older one. Asked for, never automatic on notes."""
    if not ai.available():
        raise HTTPException(400, "AI is not configured; set ANTHROPIC_API_KEY")
    item = items.get_item(item_id)
    text = "\n\n".join(t for t in (item["body_text"], item["extracted_text"]) if t).strip()
    if not text:
        raise HTTPException(400, "There's nothing to summarise yet")
    if ai.elsewhere() and private.withheld(item["title"], text):
        raise HTTPException(400, f"This looks like it holds a password or an identity document, so it isn't sent to {ai.name()}.")
    try:
        summary = organise_ai.summarise(item["title"], text)
    except Exception as e:
        # The person asked and is waiting: say why.
        logging.getLogger(__name__).exception("couldn't summarise %s", item_id)
        raise HTTPException(502, organise_ai.explain(e)) from e
    if not summary:
        raise HTTPException(502, "The AI didn't write a summary. Try again.")
    return items.update_item(item_id, {"summary": summary}, revision=False)


@routes.post("/api/items/{item_id}/reprocess", status_code=202)
def reprocess(item_id: str):
    source = items.get_item(item_id)["source"]
    if source == "gmail":
        raise HTTPException(400, "emails are read from Gmail; there is nothing to process again")
    if source == "drive":
        with transaction() as c:
            items.enqueue(c, "drive_text", item_id, {"force": True})
        worker.wake()
        return {"queued": True}
    with transaction() as c:
        c.execute("UPDATE items SET status = 'processing', error = NULL WHERE id = ?", (item_id,))
        items.enqueue(c, "process", item_id, {"force": True}, priority=items.PRIORITY_EXTRACT)
    worker.wake()
    return {"queued": True}


@routes.get("/api/export/parts")
def export_parts():
    """What the export can hold, for choosing what to leave out."""
    from .. import export

    return export.choices()


@routes.get("/api/export")
def export_everything(leave_out: Annotated[list[str], Query()] = []):  # noqa: B006 (FastAPI copies it)
    """Everything as plain files in one zip, less the parts named in `leave_out`."""
    from datetime import date

    from .. import export

    if wrong := export.unknown_parts(leave_out):
        raise HTTPException(400, f"The export has no part called {', '.join(sorted(wrong))}")
    return StreamingResponse(export.stream_zip(leave_out), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="harbour-export-{date.today()}.zip"'})


@routes.get("/api/items/{item_id}/revisions")
def list_revisions(item_id: str):
    items.get_item(item_id)
    return items.list_revisions(item_id)


@routes.get("/api/items/{item_id}/revisions/{revision_id}")
def get_revision(item_id: str, revision_id: int):
    return items.get_revision(item_id, revision_id)


@routes.post("/api/items/{item_id}/revisions/{revision_id}/restore")
def restore_revision(item_id: str, revision_id: int):
    """Bring back an earlier version. The version being replaced is kept, so a restore can itself be undone."""
    return items.restore_revision(item_id, revision_id)


@routes.get("/api/items/{item_id}/related")
def related_items(item_id: str, limit: int = Query(5, le=20)):
    """Items closest in meaning to this one."""
    from .. import embeddings

    items.get_item(item_id)
    if not embeddings.semantic_available():
        return []
    pairs = embeddings.related(item_id, limit)
    rows = {r["id"]: r for r in listing.list_by_ids([i for i, _ in pairs])}
    return [{**rows[i], "score": round(s, 3)} for i, s in pairs if i in rows]


@routes.get("/api/items/{item_id}/connections")
def item_connections(item_id: str):
    """What an item is about, and items that mention it without linking."""
    return connections.for_item(item_id)


@routes.get("/api/items/{item_id}/written-before")
def written_before(item_id: str):
    """Earlier items about the same thing as this one, judged mostly by title."""
    return connections.written_before(item_id)


class ClipIn(BaseModel):
    url: str
    html: str | None = Field(None, max_length=15_000_000)
    title: str = ""
    selection: str = Field("", max_length=100_000)
    notebook_id: str | None = None
    tags: list[str] = []


@contextmanager
def _clip_errors():
    from .. import clipper

    try:
        yield
    except clipper.ClipError as e:
        raise HTTPException(422, str(e)) from None
    except httpx.InvalidURL:
        raise HTTPException(422, "that isn't a valid web address") from None
    except httpx.HTTPError as e:
        raise HTTPException(502, f"couldn't download the page: {e}") from None


class LookIn(BaseModel):
    url: str


@routes.post("/api/clip/look")
def look_at_page(body: LookIn):
    """The title of a page, or the name and size of a file, that an address leads to. Saves nothing."""
    from .. import clipper

    with _clip_errors():
        return clipper.look(body.url)


@routes.post("/api/clip", status_code=201)
def clip_page(body: ClipIn):
    """Save a web page as a note. Send the page's HTML to clip exactly what the browser shows."""
    from .. import clipper

    with _clip_errors():
        result = clipper.clip(body.url, body.html, body.selection, body.title, body.notebook_id or None, body.tags)
    worker.wake()
    return {**items.get_item(result["id"]), "existing": result["existing"], **clipper.result_fields(result)}


# The archives that can be imported, by ending: how each is read and what it's called to the person.
ARCHIVES = {".enex": ("enex", "an Evernote export"), ".jex": ("jex", "a Joplin export"), ".zip": ("zip", "a zip archive"),
            ".bear2bk": ("zip", "a Bear backup"), ".textpack": ("zip", "a TextPack")}


@routes.post("/api/import", status_code=202)
def import_archive(file: UploadFile = File(...), notebook: str | None = Form(None), app: str = Form("", max_length=40)):
    """Import notes from another app. `app` is its name, to call the import by."""
    name = (file.filename or "").lower()
    ending = Path(name).suffix
    if ending not in ARCHIVES:
        raise HTTPException(400, "Harbour can import a .zip, Evernote’s .enex, Joplin’s .jex and Bear’s .bear2bk.")
    fmt, called = ARCHIVES[ending]
    if fmt == "enex":
        notebook = notebook or Path(file.filename or "Evernote").stem
    # Checked now, so a wrong file is answered here rather than failing later in the background.
    start = file.file.read(512)
    file.file.seek(0)
    if fmt == "zip" and not start.startswith(b"PK"):
        raise HTTPException(400, f"This file isn't {called}.")
    if fmt == "enex" and not start.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<"):
        raise HTTPException(400, "This file isn't an Evernote export.")
    folder = tenant.data_dir() / "imports"
    folder.mkdir(exist_ok=True)
    dest = folder / f"{new_id()}{Path(name).suffix}"
    try:
        with open(dest, "wb") as out:
            shutil.copyfileobj(file.file, out)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    run = imports.start(f"{app}: {file.filename}" if app else file.filename or "Import")
    with transaction() as c:
        items.enqueue(c, "import_file", None, {"path": str(dest), "format": fmt, "notebook": notebook or None,
                                               "filename": file.filename, "import": run.id})
    worker.wake()
    return {"queued": True, "id": run.id}


@routes.post("/api/import/evernote")
def connect_evernote(request: Request):
    """Where to send the person to sign in to Evernote, which sends them back to the address they're using now."""
    try:
        return {"url": evernote.begin(request.headers.get("origin") or get_settings().public_url)}
    except Refused as e:
        raise HTTPException(400, str(e)) from None
    except httpx.HTTPError:
        raise HTTPException(502, "Evernote can’t be reached right now. Try again in a while.") from None


class EvernoteReturn(BaseModel):
    state: str = Field(max_length=200)
    code: str = Field(max_length=4000)


@routes.post("/api/import/evernote/finish", status_code=202)
def import_evernote(body: EvernoteReturn):
    """The person is back from signing in: starts bringing their notes in."""
    try:
        run_id = evernote.complete(body.state, body.code)
    except Refused as e:
        raise HTTPException(400, str(e)) from None
    except httpx.HTTPError:
        raise HTTPException(502, "Evernote can’t be reached right now. Try again in a while.") from None
    worker.wake()
    return {"id": run_id}


@routes.get("/api/imports")
def list_imports():
    """The latest imports, newest first: how far each has got, or what it brought in and left out."""
    return imports.recent()


@routes.post("/api/imports/{import_id}/undo")
def undo_import(import_id: str):
    try:
        return imports.undo(import_id)
    except imports.StillRunning:
        raise HTTPException(409, "This import is still running. It can be undone once it has finished.") from None


module = Module(name="library", routes=routes)
