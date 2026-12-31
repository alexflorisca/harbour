"""Connecting mailboxes that aren't Google's, and what Harbour does with each."""

import logging

from fastapi import HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from .. import accounts, gmail_index, mailboxes, tenant
from ..db import kv_set
from ..importers import gdrive
from ..mailboxes import connected, microsoft
from ..modules import Module, Routes
from ..scheduler import queue_once
from ..worker import worker
from .google import _page

log = logging.getLogger(__name__)

routes = Routes()


def _info(account: str) -> dict:
    about = connected.get(account) or {}
    with gdrive.using(account):
        return {"id": account, "kind": about.get("kind"), "email": about.get("email") or "", "name": about.get("name") or "",
                "label": gdrive.label_of(), "on": gdrive.service_on("gmail"), "error": gdrive.last_error(),
                "can_act": mailboxes.current().can_act()}


def _account(account: str) -> str:
    if account not in mailboxes.others():
        raise HTTPException(404, "that email account isn’t connected any more")
    return account


@routes.get("/api/mailboxes")
def list_mailboxes():
    """The connected mailboxes besides Google's, and whether Outlook can be added."""
    ours = microsoft.client()
    return {"accounts": [_info(a) for a in mailboxes.others()],
            "outlook": {"configured": ours is not None, "can_set_up": tenant.is_owner() and not microsoft.client_from_environment(),
                        "own": microsoft.client_from_environment() or microsoft.own_client(), "redirect_uri": microsoft.redirect_uri()}}


class MicrosoftClient(BaseModel):
    client_id: str = Field(max_length=100)
    client_secret: str = Field(default="", max_length=300)


def _may_set_up() -> None:
    if not tenant.is_owner():
        raise HTTPException(403, "only the person who runs this Harbour can set Outlook up")
    if microsoft.client_from_environment():
        raise HTTPException(409, "Outlook’s app ID is set in backend/.env; change it there")


@routes.put("/api/mailboxes/outlook/client", status_code=204)
def set_microsoft_client(body: MicrosoftClient):
    """Use an app the person registered with Microsoft instead of Harbour's, with no file edits or restart."""
    _may_set_up()
    client_id = body.client_id.strip()
    if not microsoft.CLIENT_ID.fullmatch(client_id):
        raise HTTPException(400, "That isn’t an application ID: it looks like 00000000-0000-0000-0000-000000000000")
    microsoft.save_client(client_id, body.client_secret.strip())


@routes.delete("/api/mailboxes/outlook/client", status_code=204)
def drop_microsoft_client():
    """Go back to the app that comes with Harbour."""
    _may_set_up()
    microsoft.forget_client()


def _begin(account: str) -> dict:
    """Start reading a mailbox just connected."""
    with gdrive.using(account):
        if mailboxes.enabled():
            queue_once("gmail_sync", priority=gmail_index.SYNC_PRIORITY)
        queue_once("mail_refresh")
        info = _info(account)
    worker.wake()
    return info


class ConnectIn(BaseModel):
    back: str = Field(default="/settings?tab=connections", max_length=300)


@routes.post("/api/mailboxes/outlook/connect")
def outlook_connect(body: ConnectIn):
    """Begin signing in to Microsoft: a code to type at an address, or an address to go to."""
    try:
        return microsoft.start(gdrive.safe_back(body.back))
    except (microsoft.CantSignIn, gdrive.DriveError) as e:
        raise _refused(e) from e


@routes.post("/api/mailboxes/outlook/connect/{sign_in}")
def outlook_connected(sign_in: str):
    """Whether the code has been typed yet, and the account once it has."""
    try:
        account = microsoft.finish_with_code(sign_in)
    except (microsoft.CantSignIn, gdrive.DriveError) as e:
        raise _refused(e) from e
    return {"done": account is not None, "account": _begin(account) if account else None}


def _refused(e: Exception) -> HTTPException:
    if isinstance(e, microsoft.CantSignIn):
        return HTTPException(400, str(e))
    return HTTPException(502, "Microsoft isn’t answering right now. Try again in a moment.")


@routes.get("/api/mailboxes/outlook/callback")
def outlook_callback(state: str = "", code: str | None = None, error: str | None = None, error_description: str | None = None):
    """Where Microsoft sends the browser back. A sign-in can only be finished by the person who started it: it is kept
    with their library, which this request has to be signed in to."""
    if accounts.enabled() and tenant.current() is None:
        return _page("Sign in to Harbour in this browser first, then connect Outlook again.", status=401)
    try:
        account, back = microsoft.finish_with_redirect(state, code, error, error_description)
    except microsoft.CantSignIn as e:
        return _page(str(e), "/settings?tab=connections", 400)
    except gdrive.DriveError:
        return _page("Microsoft isn’t answering right now. Try again in a moment.", "/settings?tab=connections", 502)
    _begin(account)
    return RedirectResponse(back + ("&" if "?" in back else "?") + "outlook=added")


class OnIn(BaseModel):
    on: bool


@routes.put("/api/mailboxes/{account}/on")
def mailbox_on(account: str, body: OnIn):
    """Stop reading a mailbox without disconnecting it, which drops what was read, or read it again."""
    account = _account(account)
    with gdrive.using(account):
        kv_set(gdrive.key("gmail_off"), None if body.on else "1")
        if body.on:
            return _begin(account)
        gmail_index.forget()
        # The Email page follows on its next look; asking it now saves waiting for that.
        queue_once("mail_refresh")
        info = _info(account)
    worker.wake()
    return info


class LabelIn(BaseModel):
    label: str = Field(max_length=200)


@routes.put("/api/mailboxes/{account}/label")
def mailbox_label(account: str, body: LabelIn):
    """Name an account in your own words, such as "Work" or "Personal"."""
    account = _account(account)
    gdrive.set_label(body.label, account)
    return _info(account)


@routes.delete("/api/mailboxes/{account}", status_code=204)
def remove_mailbox(account: str):
    """Disconnect a mailbox: its mail leaves Harbour. Nothing changes in the mailbox itself."""
    account = _account(account)
    with gdrive.using(account):
        # Turned off first, so a sync under way stops rather than putting back what is dropped here.
        kv_set(gdrive.key("gmail_off"), "1")
        gmail_index.forget()
        mailboxes.remove()
    # Takes its mail off the Email page.
    queue_once("mail_refresh")
    worker.wake()


module = Module(name="mailboxes", routes=routes)
