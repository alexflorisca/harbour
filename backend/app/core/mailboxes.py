"""Connecting mailboxes that aren't Google's, and what Harbour does with each."""

import logging
import re
import threading

from fastapi import HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from .. import accounts, gmail_index, mailboxes, tenant
from ..db import kv_set
from ..importers import gdrive
from ..mailboxes import connected, imap, imap_server, microsoft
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
                        "own": microsoft.client_from_environment() or microsoft.own_client(), "redirect_uri": microsoft.redirect_uri()},
            # Proton's app has to be on the same computer as Harbour, which can only be whoever runs it.
            "providers": [{"id": p.id, "name": p.name, "domains": p.domains, "how": p.how, "link": p.link, "imap": [p.imap, p.imap_port],
                           "smtp": [p.smtp, p.smtp_port],
                           "own": p.own} for p in imap_server.PROVIDERS if p.id != "proton" or not accounts.enabled()]}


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


class ServerIn(BaseModel):
    host: str = Field(max_length=253)
    port: int = Field(ge=1, le=65535)


class ImapIn(BaseModel):
    # What is wrong with these is said by hand, as a refusal from here would repeat everything sent, the password too.
    email: str = ""
    password: str = ""
    provider: str | None = Field(default=None, max_length=20)
    imap: ServerIn | None = None
    smtp: ServerIn | None = None
    user: str | None = Field(default=None, max_length=254)
    certificate: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


ADDRESS = re.compile(r"[^@\s<>,;:\"\\()\[\]]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")


def _as_before(email: str) -> imap_server.Way | None:
    """How an account already connected is reached, so that signing in again takes only its password."""
    account = connected.account_id(imap_server.KIND, email.lower())
    if account not in mailboxes.others():
        return None
    with gdrive.using(account):
        return imap_server.way()


@routes.post("/api/mailboxes/imap")
def imap_connect(body: ImapIn):
    """Connect a mailbox by its address and a password, once both reading and sending have been tried. `certificate` is
    asked for when a mail app on this computer has one of its own: the person says whether it is to be trusted."""
    email, password = body.email.strip(), body.password.strip()
    if len(email) > 254 or not ADDRESS.fullmatch(email):
        raise HTTPException(400, "That isn’t a whole email address")

    if len(password) > 500:
        raise HTTPException(400, "That password is too long")

    def server(given: ServerIn | None) -> tuple[str, int] | None:
        return (given.host.strip(), given.port) if given and given.host.strip() else None

    try:
        way = _as_before(email) if not (body.provider or body.imap or body.smtp) else None
        if not way:
            way = imap_server.sort_out(email, body.provider, server(body.imap), server(body.smtp), body.user)
        way.certificate = body.certificate or way.certificate
        if way.name in ("Yahoo", "AOL", "iCloud"):
            # They show these with spaces in between, to be easier to read.
            password = password.replace(" ", "")
        # Each try waits on a server someone chose, for minutes if it's slow on purpose.
        trying = tenant.state("imap_connecting", lambda: threading.BoundedSemaphore(2))
        if not trying.acquire(blocking=False):
            raise HTTPException(429, "Harbour is still trying the last one. Wait a moment")
        try:
            account = imap.connect_account(email, password, way)
        finally:
            trying.release()
    except imap_server.UnknownCertificate as e:
        return {"account": None, "certificate": e.fingerprint}
    except imap_server.CantConnect as e:
        raise HTTPException(400, str(e)) from e
    return {"account": _begin(account), "certificate": None}


@routes.get("/api/mailboxes/{account}/folders")
def mailbox_folders(account: str):
    """Which of the folders Harbour puts mail in this mailbox hasn't got, by name."""
    account = _account(account)
    with gdrive.using(account):
        if mailboxes.of(account) is not imap.mailbox or gdrive.last_error() or not gdrive.service_on("gmail"):
            return {"missing": []}
        with mailboxes.first():
            return {"missing": imap.missing()}


@routes.post("/api/mailboxes/{account}/folders", status_code=204)
def make_folders(account: str):
    """Make those folders."""
    account = _account(account)
    if mailboxes.of(account) is not imap.mailbox:
        raise HTTPException(404, "this account has all the folders it needs")
    with gdrive.using(account), mailboxes.first():
        imap.make_missing()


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
        mailboxes.let_go()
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
