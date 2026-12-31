"""Gmail: how reading it is going, which labels to leave out, and emails' attachments."""

from fastapi import HTTPException, Query
from fastapi.responses import Response

from .. import gmail_index, mailboxes, related
from ..db import connect, kv_set
from ..importers import gdrive
from ..mailboxes import gmail_push
from ..modules import Module, Routes
from ..scheduler import queue_once
from ..web import file_headers
from ..worker import worker
from .common import LeaveOut
from .google import account_id

routes = Routes()


def _account(account: str) -> str:
    """The account in an address, Google's or another."""
    return account if account in mailboxes.others() else account_id(account)


def _why(e: gdrive.DriveError) -> str:
    """For a failure in a mailbox that is no longer the account in effect."""
    return mailboxes.say(e) if mailboxes.name_of(e) != "Gmail" else gdrive.explain(str(e), "Gmail")["text"]


@routes.delete("/api/integrations/gmail", status_code=204)
def gmail_disconnect(account: str = "main"):
    """Stop indexing an account's Gmail and drop the emails from search. Google keeps the permission until it is
    removed in the Google account, since Drive shares the connection."""
    with gdrive.using(_account(account)):
        kv_set(gdrive.key("gmail_off"), "1")
        gmail_push.stop_asking()
        gmail_index.forget()


@routes.get("/api/gmail/status")
def gmail_status():
    """How reading each account's Gmail is going. The main account's (or the first's) fields are also at the top,
    for older clients."""
    from .. import gmail_attachments

    found = []
    for account in gmail_index.accounts():
        with gdrive.using(account):
            found.append({**gmail_index.status(), "account": account or "main"})
    with connect() as c:
        attachments = gmail_attachments.counts(c)
    first = found[0] if found else gmail_index.status()
    return {**first, "accounts": found, "attachments": attachments}


@routes.get("/api/gmail/labels")
def gmail_labels(account: str = "main"):
    with gdrive.using(_account(account)):
        if not gmail_index.enabled():
            raise HTTPException(400, "That mailbox isn’t connected")
        try:
            with mailboxes.first():
                return {"labels": gmail_index.labels()}
        except gdrive.DriveError as e:
            raise HTTPException(502, mailboxes.current().explain(str(e))["text"]) from None


@routes.get("/api/gmail/made")
def made_from_email(thread: str = Query(pattern=r"^[0-9a-zA-Z_-]{1,64}$")):
    """The tasks, events and receipts already made from an email conversation."""
    return related.made_from_email(thread)


@routes.put("/api/gmail/labels/{label_id}")
def gmail_leave_out(label_id: str, body: LeaveOut, account: str = "main"):
    """Leave a Gmail label's mail out of Harbour, or bring it back."""
    with gdrive.using(_account(account)):
        if not gmail_index.enabled():
            raise HTTPException(400, "That mailbox isn’t connected")
        try:
            n = gmail_index.leave_out(label_id, body.left_out)
        except gdrive.DriveError as e:
            raise HTTPException(502, mailboxes.current().explain(str(e))["text"]) from None
        if not body.left_out:
            queue_once("gmail_sync", {"full": True}, priority=gmail_index.SYNC_PRIORITY)
    worker.wake()
    return {"dropped": n}


@routes.get("/api/gmail/messages/{message_id}/attachments/{part_id}")
def gmail_attachment(message_id: str, part_id: str, download: bool = False):
    """An email's attachment, fetched from Gmail when opened, since Harbour keeps only its text."""
    from .. import gmail_attachments

    with connect() as c:
        if not c.execute("SELECT 1 FROM gmail_messages WHERE id = ?", (message_id,)).fetchone():
            raise HTTPException(404, "email not found")
    with gdrive.using(gmail_index.account_of(message_id)):
        if not gmail_index.enabled():
            raise HTTPException(400, "That mailbox isn’t connected")
    try:
        with mailboxes.first():
            data, filename, mime = gmail_attachments.open_attachment(message_id, part_id)
    except LookupError:
        raise HTTPException(404, "attachment not found") from None
    except gdrive.DriveError as e:
        raise HTTPException(502, _why(e)) from None
    media_type, headers = file_headers(filename, mime, download)
    return Response(data, media_type=media_type, headers={**headers, "Cache-Control": "private, max-age=3600"})


@routes.post("/api/gmail/sync", status_code=202)
def gmail_sync(full: bool = False):
    """Check every account's Gmail now."""
    found = gmail_index.accounts()
    if not found:
        raise HTTPException(400, "That mailbox isn’t connected")
    for account in found:
        with gdrive.using(account):
            queue_once("gmail_sync", {"full": full}, priority=gmail_index.SYNC_PRIORITY)
    worker.wake()
    return {"queued": True}


module = Module(name="gmail", routes=routes)
