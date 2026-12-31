"""Text from email attachments, so search and receipts cover what's in them.

Only the text is kept. The files stay in the mailbox and are fetched again when someone opens one. Attachments are
read one email at a time as background work, newest first, sharing Gmail's quota with the sync.
"""

import logging
import re
import sqlite3
import threading

from . import gmail_index, items, mailboxes
from .mailboxes import gmail
from .db import connect, kv_get, kv_set, transaction
from .extract import PasswordProtected, extract
from .importers import gdrive

log = logging.getLogger(__name__)

MAX_BYTES = 25_000_000  # Gmail's own limit for an attachment
MAX_TEXT = 30_000  # per attachment
MAX_TOTAL = 100_000  # per email
MAX_FILES = 100  # per email: one can be made of thousands of tiny ones
# New mail with attachments waits behind the sync; a receipt goes ahead so it shows up quickly. Mail indexed before
# attachments were read waits behind everything else.
NEW_PRIORITY = -2
RECEIPT_PRIORITY = 0
BACKFILL_PRIORITY = -20

KINDS = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "text/plain": "text", "text/csv": "text", "text/markdown": "text", "text/html": "html",
}
EXTENSIONS = {".pdf": "pdf", ".docx": "docx", ".txt": "text", ".csv": "text", ".md": "text", ".html": "html",
              ".htm": "html", ".jpg": "image", ".jpeg": "image", ".png": "image", ".heic": "image", ".webp": "image"}
AS_KIND = {
    "pdf": ("file.pdf", "application/pdf"),
    "docx": ("file.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "text": ("file.txt", "text/plain"), "html": ("file.html", "text/html"), "image": ("file.img", "image/unknown"),
}
# Reading text from a picture is slow, so only pictures that sound like a document get it: a photo of a receipt,
# not holiday snaps or the logo in a signature.
DOCUMENT_WORDS = re.compile(
    r"receipt|invoice|bill\b|statement|scan|document|ticket|letter|contract|order|booking|confirmation|payslip|"
    r"form\b|certificate|quote|estimate|prescription|policy", re.IGNORECASE)
SMALL_IMAGE = 40_000
INLINE_IMAGE = 300_000


NOT_DOCUMENTS = re.compile(r"\.(?:ics|vcs|vcf|p7s|asc|sig|eml)$", re.IGNORECASE)


def _kind(filename: str, mime: str) -> str | None:
    mime = (mime or "").split(";")[0].strip().lower()
    # Calendar invites, contact cards and signatures are sent as text but aren't worth searching.
    if NOT_DOCUMENTS.search(filename) or mime in ("text/calendar", "text/vcard", "text/x-vcard"):
        return None
    if mime in KINDS:
        return KINDS[mime]
    if mime.startswith("image/") and mime not in ("image/gif", "image/svg+xml"):
        return "image"
    ext = re.search(r"\.[a-z0-9]+$", filename.lower())
    return EXTENSIONS.get(ext[0]) if ext else None


def parts(payload: dict) -> list[dict]:
    """The attachments in a message, from the payload already read."""
    found = []
    for part in gmail_index._parts(payload):
        body = part.get("body") or {}
        if not part.get("filename") or not (body.get("attachmentId") or body.get("data")):
            continue
        headers = {h["name"].lower(): h["value"] for h in part.get("headers") or []}
        found.append({
            "part_id": part.get("partId") or "", "filename": part["filename"][:300],
            "mime": part.get("mimeType") or "", "size": int(body.get("size") or 0),
            "inline": "content-id" in headers or headers.get("content-disposition", "").startswith("inline"),
            "body": body,
        })
    return found


def skip_reason(part: dict, subject: str) -> str | None:
    """Why an attachment isn't worth reading, or None if it is."""
    kind = _kind(part["filename"], part["mime"])
    if not kind:
        return "no text to read"
    if part["size"] > MAX_BYTES:
        return "too large"
    if kind == "image":
        if part["size"] < SMALL_IMAGE or (part["inline"] and part["size"] < INLINE_IMAGE):
            return "picture in the email"
        if not DOCUMENT_WORDS.search(f"{part['filename']} {subject}"):
            return "photo"
    return None


def full_scan_running() -> bool:
    """Whether Gmail is being read from scratch, as opposed to a quick check for new mail."""
    if kv_get("gmail_history_id"):
        return False
    with connect() as c:
        return c.execute("SELECT 1 FROM jobs WHERE type = 'gmail_sync' AND status = 'running'").fetchone() is not None


def worth_queueing(payload: dict) -> bool:
    subject = gmail_index._headers(payload).get("subject", "")
    return any(skip_reason(p, subject) is None for p in parts(payload))


def queue(c: sqlite3.Connection, item_id: str, message_id: str, receipt_like: bool,
          priority: int | None = None) -> None:
    if priority is None:
        priority = RECEIPT_PRIORITY if receipt_like else NEW_PRIORITY
    items.enqueue(c, "gmail_attachments", item_id, {"message_id": message_id}, priority=priority)


# ---------- reading ----------


def _download(message_id: str, part: dict) -> bytes:
    return mailboxes.current().attachment(message_id, part["body"])


def fetch_message(message_id: str) -> dict | None:
    return mailboxes.current().message(message_id)


def read(message_id: str) -> None:
    """Read the text of a message's attachments into its email item, then look again for a receipt."""
    with gdrive.using(gmail_index.account_of(message_id)):
        _read(message_id)


def _read(message_id: str) -> None:
    if not gmail_index.enabled():
        return
    with connect() as c:
        row = c.execute("SELECT item_id FROM gmail_messages WHERE id = ?", (message_id,)).fetchone()
        if not row or not row["item_id"]:
            return
        done = {r["part_id"] for r in c.execute(
            "SELECT part_id FROM gmail_attachments WHERE message_id = ? AND status != 'pending'", (message_id,))}
    msg = fetch_message(message_id)
    if not msg:
        return
    payload = msg.get("payload") or {}
    subject = gmail_index._headers(payload).get("subject", "")
    found = [p for p in parts(payload)[:MAX_FILES] if p["part_id"] not in done]
    with transaction() as c:
        for p in found:
            reason = skip_reason(p, subject)
            c.execute(
                """INSERT INTO gmail_attachments (message_id, part_id, filename, mime, size, status, reason)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (message_id, part_id) DO UPDATE SET status = excluded.status, reason = excluded.reason""",
                (message_id, p["part_id"], p["filename"], p["mime"], p["size"], "skipped" if reason else "pending",
                 reason))
    try:
        _read_parts(message_id, found, subject)
    finally:
        # Whatever was read is searchable even if a later file stopped the job.
        with transaction() as c:
            merged = _merge_text(c, message_id, row["item_id"])
    if not merged:
        return
    from . import receipt_text, receipts

    if receipt_text.EMAIL_SUBJECT.search(subject):
        receipts.from_email(row["item_id"])


def _read_parts(message_id: str, found: list[dict], subject: str) -> None:
    document_like = bool(DOCUMENT_WORDS.search(subject))
    for p in found:
        if skip_reason(p, subject):
            continue
        try:
            data = _download(message_id, p)
            # A scanned PDF is read with OCR only when the email looks like it carries a document worth it.
            kind = _kind(p["filename"], p["mime"])
            # The extractor is chosen by the kind decided above, so a sender's mismatched name and type can't
            # send a file to a reader it wasn't checked for, such as audio transcription.
            name, mime = AS_KIND[kind]
            text = extract(data, name, mime, ocr=document_like or kind == "image").text
            status, reason = "done", None
        except gdrive.DriveError as e:
            if gdrive.is_transient(e) or gmail.SLOW_DOWN.search(str(e)):
                raise
            text, status, reason = "", "failed", gdrive.plain(str(e))[:300]
        except PasswordProtected:
            text, status, reason = "", "failed", "needs a password"
        except Exception as e:  # A broken file mustn't hold back the rest of the email.
            if gdrive.is_transient(e):
                raise
            log.warning("couldn't read attachment %s of %s: %s", p["filename"], message_id, e)
            text, status, reason = "", "failed", "couldn't read this file"
        with transaction() as c:
            c.execute("UPDATE gmail_attachments SET status = ?, reason = ?, text = ? WHERE message_id = ? AND part_id = ?",
                      (status, reason, re.sub(r"\n{3,}", "\n\n", text).strip()[:MAX_TEXT], message_id, p["part_id"]))


def _merge_text(c: sqlite3.Connection, message_id: str, item_id: str) -> bool:
    """Put the attachments' text after the email's own text, which stays as it was. False if there is none."""
    row = c.execute(
        "SELECT untext(i.extracted_text) AS extracted_text, g.body_chars FROM items i JOIN gmail_messages g ON g.item_id = i.id WHERE i.id = ?",
        (item_id,)).fetchone()
    if not row:
        return False
    text = row["extracted_text"] or ""
    body = text if row["body_chars"] is None else text[:row["body_chars"]]
    sections = [f"\n\nAttachment: {r['filename']}\n{r['text']}" for r in c.execute(
        "SELECT filename, text FROM gmail_attachments WHERE message_id = ? AND status = 'done' AND text != '' "
        "ORDER BY part_id", (message_id,))]
    if not sections:
        return False
    merged = (body + "".join(sections))[:len(body) + MAX_TOTAL]
    c.execute("UPDATE items SET extracted_text = packtext(?) WHERE id = ?", (merged, item_id))
    c.execute("UPDATE gmail_messages SET body_chars = ? WHERE id = ?", (len(body), message_id))
    items.reindex(c, item_id)
    return True


def body_of(c: sqlite3.Connection, item_id: str, text: str) -> str:
    """An email item's own text without its attachments' text."""
    row = c.execute("SELECT body_chars FROM gmail_messages WHERE item_id = ?", (item_id,)).fetchone()
    return text if not row or row["body_chars"] is None else text[:row["body_chars"]]


# ---------- mail indexed before attachments were read ----------

BACKFILL_VERSION = "1"
# Jobs without an item can run side by side, and two backfills at once would queue every email twice.
_backfill_lock = threading.Lock()


def backfill() -> int:
    """Queue every indexed email with attachments that hasn't been looked at, newest first. Returns how many."""
    with _backfill_lock:
        return requeue_unfinished() + _backfill()


def requeue_unfinished() -> int:
    """Emails left part read when their job gave up, after a long Gmail outage say. Nothing else would come back
    to them, and they'd say "reading…" for ever."""
    with transaction() as c:
        rows = c.execute(
            """SELECT DISTINCT a.message_id, g.item_id FROM gmail_attachments a
               JOIN gmail_messages g ON g.id = a.message_id WHERE a.status = 'pending' AND g.item_id IS NOT NULL
               AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.type = 'gmail_attachments' AND j.item_id = g.item_id
                               AND j.status IN ('pending', 'running'))""").fetchall()
        for r in rows:
            queue(c, r["item_id"], r["message_id"], False, BACKFILL_PRIORITY)
    return len(rows)


def _backfill() -> int:
    if kv_get("gmail_attachments_backfill") == BACKFILL_VERSION or not gmail_index.enabled():
        return 0
    with connect() as c:
        known = {r["id"]: r["item_id"] for r in c.execute(
            """SELECT g.id, g.item_id FROM gmail_messages g WHERE g.item_id IS NOT NULL
               AND NOT EXISTS (SELECT 1 FROM gmail_attachments a WHERE a.message_id = g.id)""")}
        waiting = {r["item_id"] for r in c.execute(
            "SELECT item_id FROM jobs WHERE type = 'gmail_attachments' AND status IN ('pending', 'running')")}
    queued = 0
    for ids in gmail.with_files():
        if not gmail_index.enabled():
            return queued
        todo = [(i, known[i]) for i in ids if i in known and known[i] not in waiting]
        with transaction() as c:
            for message_id, item_id in todo:
                queue(c, item_id, message_id, False, BACKFILL_PRIORITY)
        queued += len(todo)
    kv_set("gmail_attachments_backfill", BACKFILL_VERSION)
    log.info("gmail: queued %d older emails to read attachments from", queued)
    return queued


# ---------- opening one ----------


def open_attachment(message_id: str, part_id: str) -> tuple[bytes, str, str]:
    """The file, fetched from Gmail: (data, filename, mime). Raises LookupError if it's gone."""
    with gdrive.using(gmail_index.account_of(message_id)):
        msg = fetch_message(message_id)
        for p in parts((msg or {}).get("payload") or {}):
            if p["part_id"] == part_id:
                return _download(message_id, p), p["filename"], p["mime"]
    raise LookupError(part_id)


def for_message(c: sqlite3.Connection, message_id: str) -> list[dict]:
    return [dict(r) for r in c.execute(
        "SELECT part_id, filename, mime, size, status, reason FROM gmail_attachments WHERE message_id = ? "
        "ORDER BY part_id", (message_id,))]


def counts(c: sqlite3.Connection) -> dict:
    row = c.execute(
        """SELECT SUM(status = 'done') AS read,
                  (SELECT COUNT(*) FROM jobs WHERE type = 'gmail_attachments' AND status IN ('pending', 'running'))
                  AS waiting FROM gmail_attachments""").fetchone()
    return {"read": row["read"] or 0, "waiting": row["waiting"] or 0}
