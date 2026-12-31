"""Jobs that read an item's files and say what it is: text, layout, title, organising, receipts, people."""

import logging
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from .. import ai, auto_tags, clipper, entities, gmail_attachments, items, meetings, notebook_covers, private, receipt_text, receipts, recordings
from ..db import connect, transaction
from ..extract import Extraction, PasswordProtected, extract
from ..layout import supports as layout_supports
from ..layout import to_markdown
from ..organise import suggest
from ..reminders import replace_auto
from ..storage import get_storage
from ..titles import make_title, needs_title, titles_available
from ..titles import warm_soon as warm_titles
from ..videos import first_video, video_title, wants_video_title
from .queue import Later, transient
from .registry import handler

log = logging.getLogger(__name__)


def _files_of(item_id: str) -> tuple[list[sqlite3.Row], dict[str, str]]:
    """An item's own files, oldest first, and where the copies made searchable by OCR are stored, by file name."""
    with connect() as c:
        files = c.execute(
            "SELECT * FROM files WHERE item_id = ? AND role = 'original' ORDER BY created_at", (item_id,)
        ).fetchall()
        searchable = {
            r["filename"]: r["storage_key"]
            for r in c.execute("SELECT filename, storage_key FROM files WHERE item_id = ? AND role = 'searchable'", (item_id,))
        }
    return files, searchable


@handler("process")
def process_item(item_id: str, payload: dict) -> None:
    warm_titles()
    files, searchable = _files_of(item_id)
    texts: list[str] = []
    unread: list[tuple[str, Exception]] = []

    def show_partial(text: str) -> None:
        # The item view polls while processing, so a long recording's transcript fills in as it goes.
        with connect() as c:
            c.execute("UPDATE items SET extracted_text = packtext(?) WHERE id = ?", ("\n\n".join([*texts, text]), item_id))

    for f in files:
        if f["processed"] and not payload.get("force"):
            texts.append(f["text"] or "")
            continue
        try:
            result = _read_file(f, show_partial)
        except Exception as e:
            # One damaged file among several shouldn't keep the others' text out of search.
            if transient(e) or len(files) == 1:
                raise
            log.warning("couldn't read %s in %s: %s", f["filename"], item_id, e)
            unread.append((f["filename"], e))
            result = Extraction("")
        texts.append(result.text)
        _keep_text(item_id, f, result.text, result.searchable_pdf if f["filename"] not in searchable else None)

    if unread and len(unread) == len(files):
        raise unread[0][1]
    # Before it shows as ready, so someone who added it as a receipt sees it turn into one.
    receipts.lay_out_added(item_id, "\n\n".join(t for t in texts if t))
    _mark_ready(item_id, files, "\n\n".join(t for t in texts if t), [name for name, _ in unread], bool(payload.get("force")))


def _read_file(f: sqlite3.Row, show_partial: Callable[[str], None]) -> Extraction:
    storage = get_storage()
    try:
        local = storage.local_path(f["storage_key"])
        source = local if local and local.is_file() else storage.read(f["storage_key"])
        return extract(source, f["filename"], f["mime"], show_partial)
    except PasswordProtected:
        # Still worth keeping and opening; there's just no text to search, and retrying won't change that.
        return Extraction("")


def _keep_text(item_id: str, f: sqlite3.Row, text: str, searchable_pdf: bytes | None) -> None:
    """Store a file's text, and the copy of it that OCR gave a text layer if there is one."""
    searchable = items.put_file(item_id, f["filename"], searchable_pdf, "application/pdf") if searchable_pdf else None
    try:
        with transaction() as c:
            # The item can be deleted for good while its text is being read.
            if not c.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
                raise items.NotFound(item_id)
            c.execute("UPDATE files SET text = ?, processed = 1 WHERE id = ?", (text, f["id"]))
            if searchable:
                items.record_file(c, searchable, role="searchable")
    except BaseException:
        if searchable:
            searchable.discard()
        raise


def _mark_ready(item_id: str, files: list[sqlite3.Row], text: str, unread: list[str], force: bool) -> None:
    """Give the item the text of its files and queue what follows from it."""
    # The title is written with the text, so the item never shows as ready under its file name.
    title, read_title = _title_with_text(item_id, text)
    with transaction() as c:
        texts = [r["text"] for r in c.execute(
            "SELECT text FROM files WHERE item_id = ? AND role = 'original' AND text != '' ORDER BY created_at", (item_id,))]
        c.execute(
            "UPDATE items SET extracted_text = packtext(?), status = 'ready', error = ?, updated_at = updated_at WHERE id = ?",
            ("\n\n".join(texts), f"Couldn't read {', '.join(unread)}." if unread else None, item_id),
        )
        items.reindex(c, item_id)
        # Search is ready at this point; the jobs below only add titles, layout and organisation.
        if title:
            _set_auto_title(c, item_id, title, read_title)
        item = c.execute("SELECT title, title_is_auto, kind FROM items WHERE id = ?", (item_id,)).fetchone()
        if not item:
            raise items.NotFound(item_id)
        if titles_available() and texts and needs_title(item["title"], bool(item["title_is_auto"])):
            items.enqueue(c, "title", item_id, priority=items.PRIORITY_SOON)
        if any(layout_supports(f["filename"], f["mime"]) for f in files):
            items.enqueue(c, "layout", item_id, {"force": force})
        if ai.available():
            items.enqueue(c, "organise", item_id)
        if texts and receipt_text.looks_like_receipt("\n\n".join(texts)):
            items.enqueue(c, "receipt", item_id, priority=items.PRIORITY_SOON)


@handler("layout")
def layout_item(item_id: str, payload: dict) -> None:
    """Store Markdown for display. Deliberately touches neither the plain text nor the search index."""
    storage = get_storage()
    files, searchable = _files_of(item_id)
    for f in files:
        if not layout_supports(f["filename"], f["mime"]) or (f["markdown"] and not payload.get("force")):
            continue
        # The OCR'd copy has a text layer, so Docling can skip its own OCR.
        key = searchable.get(f["filename"], f["storage_key"])
        name = f["filename"] if key == f["storage_key"] else f["filename"].rsplit(".", 1)[0] + ".pdf"
        try:
            markdown = to_markdown(storage.read(key), name)
        except Exception:
            log.exception("layout failed for %s; keeping plain text only", f["filename"])
            markdown = ""
        with transaction() as c:
            c.execute("UPDATE files SET markdown = ? WHERE id = ?", (markdown, f["id"]))
    with transaction() as c:
        parts = [r["markdown"] for r in c.execute(
            "SELECT markdown FROM files WHERE item_id = ? AND role = 'original' AND markdown != '' ORDER BY created_at",
            (item_id,))]
        c.execute("UPDATE items SET extracted_markdown = ? WHERE id = ?", ("\n\n---\n\n".join(parts), item_id))


def _title_from(kind: str, body_text: str, extracted: str) -> str:
    if kind == "audio":
        return make_title("\n\n".join(t for t in (body_text, extracted) if t))
    return make_title(body_text, extracted)


def _title_with_text(item_id: str, extracted: str) -> tuple[str, str]:
    """A title for an item whose text was just read, and the title it replaces. Empty when none is needed or made."""
    with connect() as c:
        item = c.execute("SELECT title, title_is_auto, kind, body_text, source FROM items WHERE id = ?", (item_id,)).fetchone()
    if not item or not extracted.strip() or not titles_available():
        return "", ""
    # A file saved from a link is named by its address, which seldom says what it is.
    named_by_address = item["source"] == "web" and item["title_is_auto"]
    if not named_by_address and not needs_title(item["title"], bool(item["title_is_auto"])):
        return "", ""
    try:
        return _title_from(item["kind"], item["body_text"], extracted), item["title"]
    except Exception:
        # The title job queued after the text tries again; the text matters more than the title.
        log.exception("couldn't title %s with its text", item_id)
        return "", ""


def _set_auto_title(c: sqlite3.Connection, item_id: str, title: str, replacing: str) -> None:
    """Title an item, unless its title is no longer the one the new title was made to replace: one typed by the user
    or set by auto-organise meanwhile wins."""
    items.save_revision(c, item_id, force=True)
    c.execute("UPDATE items SET title = ?, title_is_auto = 1 WHERE id = ? AND title = ?", (title, item_id, replacing))
    items.reindex(c, item_id)


@handler("title")
def title_item(item_id: str, payload: dict) -> None:
    item = items.get_item(item_id)
    # A note that begins with a video is named after it, replacing a title Harbour made from the text.
    video = first_video(item["body_html"]) if wants_video_title(item) else None
    title = video_title(video) if video else ""
    if not title:
        if not needs_title(item["title"], item["title_is_auto"]):
            return
        title = _title_from(item["kind"], item["body_text"], item["extracted_text"])
    if not title or title == item["title"]:
        return
    with transaction() as c:
        _set_auto_title(c, item_id, title, item["title"])


@handler("organise")
def organise_item(item_id: str, payload: dict) -> None:
    item = items.get_item(item_id)
    text = "\n\n".join(t for t in (item["body_text"], item["extracted_text"]) if t).strip()
    if not text and not item["title"]:
        return
    if ai.elsewhere() and private.sensitive(item["title"], text):
        return
    notebooks = [n["name"] for n in items.list_notebooks()]
    result = suggest(item["title"], text, notebooks)
    if not result:
        return
    with transaction() as c:
        current = c.execute("SELECT title_is_auto, notebook_id, title, summary FROM items WHERE id = ?", (item_id,)).fetchone()
        if not current:
            return
        # A note that begins with a video keeps the video's name.
        replaceable = (current["title_is_auto"] or needs_title(current["title"], False)) and not first_video(
            item["body_html"])
        title = result["title"].strip() if replaceable and result["title"].strip() else current["title"]
        notebook_id = current["notebook_id"]
        if not notebook_id and (result.get("notebook") or "").strip():
            notebook_id = items.ensure_notebook(c, result["notebook"])
        if title != current["title"]:
            items.save_revision(c, item_id, force=True)
        # A note keeps changing as it is written, so a summary made once soon goes stale: notes get one only when
        # the person asks (summarise_item). Scans, emails and files don't change, so theirs is written here.
        # One written or changed while the AI was answering stays.
        changed = current["summary"] != item["summary"]
        summary = current["summary"] if item["kind"] == "note" or changed else result["summary"].strip()
        c.execute(
            "UPDATE items SET title = ?, summary = ?, notebook_id = ?, organised = 1 WHERE id = ?",
            (title, summary, notebook_id, item_id),
        )
        replace_auto(c, item_id, result.get("dates") or [])
        items.reindex(c, item_id)


@handler("entities")
def entities_item(item_id: str, payload: dict) -> None:
    if entities.available():
        entities.scan_item(item_id)


@handler("meeting")
def meeting(item_id: str, payload: dict) -> None:
    meetings.process(item_id, payload)


@handler("recording")
def recording(item_id: str, payload: dict) -> None:
    recordings.process(item_id, payload)


@handler("receipt")
def receipt(item_id: str, payload: dict) -> None:
    receipts.detect(item_id)


@handler("receipt_email")
def receipt_email(item_id: str, payload: dict) -> None:
    receipts.from_email(item_id)


SCAN_WAIT_SECONDS = 300


@handler("gmail_attachments")
def read_attachments(item_id: str | None, payload: dict) -> None:
    if gmail_attachments.full_scan_running():
        # A full scan uses all of Gmail's quota; reading attachments alongside it only gets both told to slow down.
        # Every waiting job is held back at once, rather than each being picked up and put back in turn.
        until = (datetime.now(UTC) + timedelta(seconds=SCAN_WAIT_SECONDS)).isoformat(timespec="seconds")
        with transaction() as c:
            c.execute("UPDATE jobs SET run_after = ? WHERE type = 'gmail_attachments' AND status = 'pending'", (until,))
        raise Later(SCAN_WAIT_SECONDS)
    gmail_attachments.read(payload["message_id"])


@handler("clip_pictures")
def clip_pictures(item_id: str, payload: dict) -> None:
    """Copy a clipped page's pictures into its note."""
    if n := clipper.keep_pictures(item_id):
        log.info("kept %d pictures of a clipped page", n)


@handler("auto_tags")
def read_for_tags(item_id: str | None, payload: dict) -> None:
    auto_tags.job(item_id, payload)


@handler("notebook_cover")
def notebook_cover(item_id: str | None, payload: dict) -> None:
    notebook_covers.job(item_id, payload)
