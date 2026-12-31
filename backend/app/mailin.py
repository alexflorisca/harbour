"""Email in: messages in one IMAP folder become notes, with their attachments, every few minutes.

Point a mail filter or a forwarding rule at the folder (for example Gmail's "you+recall@gmail.com" with a filter that
applies the "Recall" label). Messages are only read, never changed or deleted.
"""

import email
import email.policy
import email.utils
import html
import imaplib
import logging
import re
import sqlite3
import ssl
from datetime import UTC
from email.message import EmailMessage

from . import addresses, ai, items
from .clipper import clean_html
from .config import get_settings
from .db import connect, kv_get, kv_set, transaction

log = logging.getLogger(__name__)

BATCH = 50
MAX_ATTACHMENT_BYTES = 50 * 1024 * 1024


def configured() -> bool:
    s = get_settings()
    return bool(s.imap_host and s.imap_user and s.imap_password)


def _connect() -> imaplib.IMAP4_SSL:
    s = get_settings()
    # imaplib skips certificate checks unless given a context; check them before the password is sent.
    conn = imaplib.IMAP4_SSL(s.imap_host, s.imap_port, ssl_context=ssl.create_default_context(), timeout=60)
    conn.login(s.imap_user, s.imap_password)
    folder = s.imap_folder if re.fullmatch(r"[\w./ -]+", s.imap_folder) else "INBOX"
    status, _ = conn.select(f'"{folder}"', readonly=True)
    if status != "OK":
        conn.logout()
        raise RuntimeError(f"the mail folder {folder!r} doesn't exist")
    return conn


def poll() -> int:
    """Import messages that arrived since the last check. Returns how many notes were added."""
    conn = _connect()
    try:
        validity = conn.response("UIDVALIDITY")[1][0]
        validity = validity.decode() if isinstance(validity, bytes) else str(validity)
        # A new UIDVALIDITY means the server renumbered the folder; Message-IDs still stop repeats.
        last = int(kv_get("mail_last_uid") or 0) if kv_get("mail_uidvalidity") == validity else 0
        status, data = conn.uid("search", None, f"UID {last + 1}:*")
        uids = sorted(int(u) for u in (data[0] or b"").split() if int(u) > last) if status == "OK" else []
        added = skipped = 0
        for uid in uids[:BATCH]:
            status, parts = conn.uid("fetch", str(uid), "(BODY.PEEK[])")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), None) if status == "OK" else None
            if raw:
                try:
                    added += import_message(raw)
                except (sqlite3.OperationalError, OSError):
                    # A busy database or storage that's briefly unreachable: leave this message for the next check.
                    raise
                except Exception:
                    log.exception("couldn't import mail %s", uid)
                    skipped += 1
            kv_set("mail_last_uid", str(uid))
        kv_set("mail_uidvalidity", validity)
        if skipped:
            # Trying again won't change a message that can't be read, so it's passed over, but not silently.
            kv_set("mailin_error", f"Couldn't import {skipped} email{'s' if skipped > 1 else ''}. They're still in "
                                   "the mailbox.")
        return added
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def _body_html(msg: EmailMessage) -> str:
    part = msg.get_body(preferencelist=("html", "plain"))
    if part is None:
        return ""
    try:
        content = part.get_content()
    except (LookupError, ValueError):
        content = part.get_payload(decode=True).decode("utf-8", "replace")
    if part.get_content_subtype() == "html":
        return clean_html(content)
    paragraphs = re.split(r"\n\s*\n", content.strip())
    return "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in paragraphs if p.strip())


def _allowed(sender: str) -> bool:
    s = get_settings()
    address = email.utils.parseaddr(sender)[1].lower()
    allowed = {a.strip().lower() for a in [s.imap_user or "", *s.imap_allowed_senders] if a.strip()}
    return address in allowed


def _forged(msg) -> bool:
    """Whether the receiving provider found the From address forged. Only the top Authentication-Results counts:
    providers add theirs above any a sender wrote in. Mail with no verdict is let through, since some providers
    add none to mail you send yourself."""
    results = msg.get_all("Authentication-Results") or []
    if not results:
        return False
    if len(str(results[0])) > addresses.MOST_CHECKS:
        return True
    found = {(check, result) for check, result, _ in addresses.verdicts(str(results[0]))}
    if ("dmarc", "fail") in found:
        return True
    return bool({("spf", "fail"), ("spf", "softfail")} & found) and ("dkim", "pass") not in found


def import_message(raw: bytes) -> int:
    """Save one message as a note. Returns 1 if added, 0 if it was already saved or isn't from an allowed sender."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    if not _allowed(str(msg.get("From") or "")):
        log.info("skipped mail from a sender not in HARBOUR_IMAP_ALLOWED_SENDERS")
        return 0
    if _forged(msg):
        log.warning("skipped mail whose sender failed SPF/DMARC checks: %s", msg.get("From"))
        return 0
    ref = (msg.get("Message-ID") or "").strip() or None
    subject = str(msg.get("Subject") or "").strip()
    sender = str(msg.get("From") or "").strip()
    try:
        sent = email.utils.parsedate_to_datetime(msg["Date"]).astimezone(UTC).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        sent = None

    attachments = []
    for part in msg.iter_attachments():
        data = part.get_payload(decode=True)
        if data and len(data) <= MAX_ATTACHMENT_BYTES:
            attachments.append((part.get_filename() or "attachment", data, part.get_content_type()))

    header = f"<p><em>From {html.escape(sender)}</em></p>" if sender else ""
    with connect() as c:
        if ref and c.execute("SELECT 1 FROM items WHERE source = 'email' AND source_ref = ?", (ref,)).fetchone():
            return 0
    item_id = items.new_id()
    stored: list[items.StoredFile] = []
    recorded = False
    try:
        for filename, data, mime in attachments:
            stored.append(items.put_file(item_id, filename, data, mime))
        with transaction() as c:
            if ref and c.execute("SELECT 1 FROM items WHERE source = 'email' AND source_ref = ?", (ref,)).fetchone():
                return 0
            items.create_item(
                c, kind="note", title=subject[:300], body_html=header + _body_html(msg), source="email", source_ref=ref,
                status="processing" if attachments else "ready", created_at=sent, item_id=item_id,
            )
            for f in stored:
                items.record_file(c, f)
            if attachments:
                items.reindex(c, item_id)
                items.enqueue(c, "process", item_id, priority=items.PRIORITY_EXTRACT)
            elif ai.available():
                items.enqueue(c, "organise", item_id)
        recorded = True
    finally:
        if not recorded:
            for f in stored:
                f.discard()
    return 1
