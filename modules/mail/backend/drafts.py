"""New emails: written over time as drafts, with files, and sent after a few seconds in which they can be taken back.

Drafts are Harbour's own, kept on its server, so one begun on the phone can be finished on the computer. Sending
marks the draft as waiting and queues a job for a few seconds later; undoing it in that time makes it a draft again.
An email is never sent twice: a send that can't be told to have worked is handed back with a note to check.
"""

import json
import logging
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from app import items, mailboxes, tenant
from app.db import connect, kv_get, now, transaction
from app.importers import gdrive
from app.scheduler import queue_once

from . import conversation, inbox, nudges, render

# How long a sent email can still be taken back. The page offers it for a little less, so a late tap still works.
HOLD = timedelta(seconds=10)
# A discarded draft can be brought back from its notification; after this it is gone.
DISCARDED_KEPT = timedelta(days=1)
MAX_FILES = conversation.MAX_FILES

log = logging.getLogger(__name__)


class Busy(Exception):
    """The draft is on its way, or gone, and can't be changed."""


def _folder(draft_id: str) -> Path:
    return tenant.data_dir() / "mail-drafts" / draft_id


def file_path(draft_id: str, file_id: str) -> Path:
    return _folder(draft_id) / file_id


def _account(public: str | None) -> str:
    """An account's id as the page gives it, "main" for the main one, if its mail can be sent from here."""
    chosen = gdrive.MAIN if public in (None, "", "main") else public
    allowed = inbox.accounts()
    if chosen in allowed:
        return chosen
    if public in (None, "") and allowed:
        return allowed[0]
    raise LookupError("account")


def _view(c, row) -> dict:
    files = c.execute("SELECT id, name, mime, size FROM mail_draft_files WHERE draft_id = ? ORDER BY added_at, id",
                      (row["id"],)).fetchall()
    text = render.html_to_text(row["html"])
    return {
        "id": row["id"], "account": row["account"] or "main", "subject": row["subject"], "html": row["html"],
        **{k: json.loads(row[f"{k}_people"]) for k in ("to", "cc", "bcc")},
        "files": [dict(f) for f in files], "status": row["status"], "error": row["error"],
        "nudge_at": row["nudge_at"],
        "snippet": " ".join(text.split())[:160], "updated_at": row["updated_at"],
    }


def _row(c, draft_id: str):
    row = c.execute("SELECT * FROM mail_drafts WHERE id = ?", (draft_id,)).fetchone()
    if not row:
        raise LookupError(draft_id)
    return row


def listing() -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT * FROM mail_drafts WHERE status IN ('draft', 'failed') ORDER BY updated_at DESC").fetchall()
        return [_view(c, r) for r in rows]


def get(draft_id: str) -> dict:
    with connect() as c:
        return _view(c, _row(c, draft_id))


def create(content: dict) -> dict:
    draft_id, account = uuid4().hex, _account(content.get("account"))
    with transaction() as c:
        c.execute("INSERT INTO mail_drafts (id, account, created_at, updated_at) VALUES (?, ?, ?, ?)",
                  (draft_id, account, now(), now()))
    return save(draft_id, content)


def save(draft_id: str, content: dict) -> dict:
    account = _account(content.get("account"))
    with transaction() as c:
        if _row(c, draft_id)["status"] not in ("draft", "failed"):
            raise Busy
        c.execute(
            """UPDATE mail_drafts SET account = ?, to_people = ?, cc_people = ?, bcc_people = ?, subject = ?, html = ?,
               nudge_at = ?, status = 'draft', error = '', updated_at = ? WHERE id = ?""",
            (account, *(json.dumps(content.get(k) or []) for k in ("to", "cc", "bcc")), content.get("subject") or "",
             content.get("html") or "", content.get("nudge_at"), now(), draft_id))
        return _view(c, _row(c, draft_id))


def discard(draft_id: str) -> None:
    with transaction() as c:
        if _row(c, draft_id)["status"] not in ("draft", "failed", "discarded"):
            raise Busy
        c.execute("UPDATE mail_drafts SET status = 'discarded', updated_at = ? WHERE id = ?", (now(), draft_id))


def restore(draft_id: str) -> dict:
    """Take back an email that hasn't left yet, or a draft just discarded."""
    with transaction() as c:
        # Together with the check in `send_job`, so it can't be both taken back and sent.
        taken = c.execute("UPDATE mail_drafts SET status = 'draft', token = '', updated_at = ? "
                          "WHERE id = ? AND status IN ('waiting', 'discarded')", (now(), draft_id)).rowcount
        row = _row(c, draft_id)
        if not taken and row["status"] not in ("draft", "failed"):
            raise Busy
        return _view(c, row)


# ---------- files ----------


def add_file(draft_id: str, name: str, mime: str, data: bytes) -> dict:
    file_id = uuid4().hex
    path = file_path(draft_id, file_id)
    with connect() as c:
        _row(c, draft_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    try:
        with transaction() as c:
            if _row(c, draft_id)["status"] not in ("draft", "failed"):
                raise Busy
            used = c.execute("SELECT coalesce(sum(size), 0) FROM mail_draft_files WHERE draft_id = ?", (draft_id,)).fetchone()[0]
            if used + len(data) > MAX_FILES:
                raise conversation.TooLarge
            c.execute("INSERT INTO mail_draft_files (id, draft_id, name, mime, size, added_at) VALUES (?, ?, ?, ?, ?, ?)",
                      (file_id, draft_id, name[:300] or "file", mime, len(data), datetime.now(UTC).isoformat()))
            c.execute("UPDATE mail_drafts SET updated_at = ? WHERE id = ?", (now(), draft_id))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return {"id": file_id, "name": name[:300] or "file", "mime": mime, "size": len(data)}


def remove_file(draft_id: str, file_id: str) -> None:
    with transaction() as c:
        if _row(c, draft_id)["status"] not in ("draft", "failed"):
            raise Busy
        gone = c.execute("DELETE FROM mail_draft_files WHERE id = ? AND draft_id = ?", (file_id, draft_id)).rowcount
    if gone:
        file_path(draft_id, file_id).unlink(missing_ok=True)


# ---------- sending ----------


def _message(draft: dict):
    message = conversation.compose(draft["subject"], draft["to"], draft["cc"], draft["bcc"])
    html = render.written_html(draft["html"])
    message.set_content(render.html_to_text(html))
    message.add_alternative(html, subtype="html")
    return message


def send(draft_id: str) -> dict:
    """Send in a few seconds, unless it's taken back first."""
    draft = get(draft_id)
    with gdrive.using(_account(draft["account"])):
        inbox._check()
        # Raises ValueError for an address that can't be one, or with nobody to send it to.
        message = _message(draft)
    token, at = uuid4().hex, datetime.now(UTC) + HOLD
    with transaction() as c:
        if not c.execute("UPDATE mail_drafts SET status = 'waiting', error = '', token = ?, updated_at = ? "
                         "WHERE id = ? AND status IN ('draft', 'failed')", (token, now(), draft_id)).rowcount:
            raise Busy
        items.enqueue(c, "mail_send", None, {"draft": draft_id, "token": token, "account": _account(draft["account"])},
                      priority=10)
        c.execute("UPDATE jobs SET run_after = ? WHERE id = last_insert_rowid()", (at.isoformat(timespec="seconds"),))
    return {"to": conversation.sent_to(message)}


def _failed(draft_id: str, why: str) -> None:
    with transaction() as c:
        c.execute("UPDATE mail_drafts SET status = 'failed', error = ?, updated_at = ? WHERE id = ?", (why, now(), draft_id))


UNSURE = "The connection dropped while it was being sent, so it may have gone. Check Sent in Gmail before sending it again."


def send_job(_item_id: str | None, payload: dict) -> None:
    """Never raises once Gmail has been asked, since a job that fails is run again."""
    import requests

    draft_id, token = payload["draft"], payload["token"]
    with transaction() as c:
        claimed = c.execute("UPDATE mail_drafts SET status = 'sending' WHERE id = ? AND status = 'waiting' AND token = ?",
                            (draft_id, token)).rowcount
        # Run a second time, because Harbour stopped halfway through the first.
        cut_off = not claimed and c.execute("SELECT 1 FROM mail_drafts WHERE id = ? AND status = 'sending' AND token = ?",
                                            (draft_id, token)).fetchone()
    if cut_off:
        _failed(draft_id, UNSURE)
    if not claimed:
        return
    try:
        inbox._check()
        draft = get(draft_id)
        message = _message(draft)
        for f in draft["files"]:
            conversation.attach(message, (_folder(draft_id) / f["id"]).read_bytes(), f["mime"], f["name"])
        with mailboxes.first():
            sent = mailboxes.current().send(message)
    except inbox.NeedsPermission:
        return _failed(draft_id, "Reconnect Google to let Harbour send email.")
    except gdrive.DriveError as e:
        return _failed(draft_id, gdrive.plain(str(e)).replace("Drive", "Gmail"))
    except (requests.RequestException, mailboxes.MaybeSent):
        return _failed(draft_id, UNSURE)
    except Exception:
        log.exception("couldn't send draft %s", draft_id)
        return _failed(draft_id, "Something went wrong in Harbour while sending it.")
    nudges.sent(sent, message, draft["nudge_at"])
    _forget(draft_id)
    queue_once("mail_refresh")


def _forget(draft_id: str) -> None:
    with transaction() as c:
        c.execute("DELETE FROM mail_draft_files WHERE draft_id = ?", (draft_id,))
        c.execute("DELETE FROM mail_drafts WHERE id = ?", (draft_id,))
    shutil.rmtree(_folder(draft_id), ignore_errors=True)


def forget_discarded() -> None:
    before = (datetime.now(UTC) - DISCARDED_KEPT).isoformat(timespec="seconds")
    with connect() as c:
        old = [r["id"] for r in c.execute("SELECT id FROM mail_drafts WHERE status = 'discarded' AND updated_at < ?", (before,))]
    for draft_id in old:
        _forget(draft_id)


def senders() -> list[dict]:
    """The accounts an email can be sent from."""
    return [{"id": a or "main", "address": kv_get(gdrive.key("gmail_address", a)) or "", "label": gdrive.label_of(a)}
            for a in inbox.accounts()]
