"""Signing in with Google, and which of its services each account gives Harbour."""

import html
import logging
from typing import Literal

import requests
from fastapi import Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from .. import accounts, drive_index, gcal, gmail_index, tenant
from ..db import kv_set, transaction
from ..importers import gdrive
from ..mailboxes import gmail_push
from ..modules import Module, Routes
from ..scheduler import queue_once
from ..worker import worker
from . import common
from .common import set_session
from .library import start_library

log = logging.getLogger(__name__)

routes = Routes()


def _page(text: str, back: str = "/", status: int = 200) -> HTMLResponse:
    """A bare page for the end of a sign-in, outside the app."""
    return HTMLResponse(
        '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<body style="font:16px system-ui;max-width:28rem;margin:20vh auto;padding:0 1.5rem;text-align:center">'
        f'<p>{html.escape(text)}</p><p><a href="{html.escape(back)}">Back to Harbour</a></p>', status_code=status)


SIGN_IN_COOKIE = "recall_signin"
NOT_SET_UP = "Google isn't set up on this Harbour yet: Settings → Connections → Google has the steps"


def _with_cookie(resp: Response, name: str, value: str) -> Response:
    resp.set_cookie(name, value, httponly=True, samesite="lax", max_age=60 * accounts.SIGN_IN_MINUTES, path="/api",
                    secure=common.settings.public_url.startswith("https://"))
    return resp


class GoogleClient(BaseModel):
    client_id: str = Field(max_length=300)
    client_secret: str = Field(max_length=300)


@routes.put("/api/integrations/google/client", status_code=204)
def set_google_client(body: GoogleClient):
    """Save the Google Cloud client pasted in Settings, so setting Google up needs no file edits or restart."""
    # With accounts on, people sign in through this client: swapping it could lock everyone out, or send their
    # sign-ins through someone else's.
    if accounts.enabled():
        raise HTTPException(403, "with accounts on, the Google client is set in backend/.env")
    if gdrive.configured() and not gdrive.client_from_settings_page():
        raise HTTPException(409, "the Google client is set in backend/.env; change it there")
    client_id, client_secret = body.client_id.strip(), body.client_secret.strip()
    if not client_id.endswith(".apps.googleusercontent.com"):
        raise HTTPException(400, "That isn't a client ID: it ends in .apps.googleusercontent.com")
    if not client_secret:
        raise HTTPException(400, "Paste the client secret too")
    gdrive.save_client(client_id, client_secret)


@routes.get("/api/integrations/google/connect")
def google_connect(back: str = "/settings"):
    """One sign-in for everything Harbour reads from Google: Drive, Gmail, Calendar and Contacts."""
    if not gdrive.configured():
        raise HTTPException(400, NOT_SET_UP)
    # The Mac app hands Google's page to the system browser, which hasn't got this cookie; remembering who started
    # it lets the sign-in finish there, as long as it is the same Google account.
    user = tenant.current() if accounts.enabled() else None
    email = gdrive.email_of(gdrive.MAIN) if gdrive.linked() else ""
    url, started = gdrive.auth_url(back, started_by=user.id if user else None, email=email)
    return _with_cookie(JSONResponse({"url": url}), SIGN_IN_COOKIE, started.nonce)


@routes.get("/api/google/accounts/connect")
def google_add_account(back: str = "/settings?tab=connections", account: str | None = None):
    """Add another Google account, for its Gmail, Drive and Calendar. Google asks which account to use, unless it's
    `account`, one added before, signing in again."""
    if not gdrive.configured():
        raise HTTPException(400, NOT_SET_UP)
    user = tenant.current() if accounts.enabled() else None
    if accounts.enabled() and not user:
        raise HTTPException(401, "sign in first")
    email = gdrive.email_of(account_id(account)) if account else ""
    url, started = gdrive.auth_url(back, started_by=user.id if user else None, add=True, email=email)
    return _with_cookie(JSONResponse({"url": url}), SIGN_IN_COOKIE, started.nonce)


def _account_info(account: str) -> dict:
    with gdrive.using(account):
        extra = next((a for a in gdrive.extra_accounts() if a["id"] == account), {})
        granted = gdrive.granted_scopes()
        return {
            "id": account or "main", "main": not account, "email": gdrive.email_of(), "label": gdrive.label_of(),
            "name": extra.get("name") or "", "picture": extra.get("picture"),
            "error": gdrive.last_error(),
            "services": {s: {"on": gdrive.service_on(s), "granted": gdrive.service_scope(s) in granted}
                         for s in gdrive.SERVICES},
        }


def account_id(account: str) -> str:
    """An account from its id in a URL, where the main account is "main"."""
    account = "" if account == "main" else account
    if account not in gdrive.account_ids():
        raise HTTPException(404, "that Google account isn't connected")
    return account


@routes.get("/api/google/accounts")
def google_accounts():
    """Every connected Google account, and which of its Gmail, Drive and Calendar Harbour uses."""
    return {"configured": gdrive.configured(), "accounts": [_account_info(a) for a in gdrive.account_ids()]}


class ServiceIn(BaseModel):
    on: bool


@routes.put("/api/google/accounts/{account}/services/{service}")
def google_account_service(account: str, service: str, body: ServiceIn):
    """Tick or untick Gmail, Drive or Calendar for one account. Unticked, Harbour stops using it and drops what it
    had read from it; ticked again, it reads it afresh."""
    if service not in gdrive.SERVICES:
        raise HTTPException(404, "no such service")
    account = account_id(account)
    with gdrive.using(account):
        kv_set(gdrive.key(f"{service}_off"), None if body.on else "1")
        if service == "gmail":
            if body.on and gdrive.gmail_granted():
                queue_once("gmail_sync", priority=gmail_index.SYNC_PRIORITY)
            elif not body.on:
                gmail_push.stop_asking()
                gmail_index.forget()
            # The Email page follows on its next look; asking it now saves waiting for that.
            queue_once("mail_refresh")
        elif service == "drive":
            if body.on and gdrive.connected():
                queue_once("drive_sync")
            elif not body.on:
                drive_index.forget()
        else:
            gcal.clear_cache()
            if not body.on:
                # Gone from search and Ask now, not at the next hourly calendar sync.
                with transaction() as c:
                    c.execute("DELETE FROM calendar_events WHERE account = ?", (account,))
        info = _account_info(account)
    if service == "calendar":
        # Reads a newly ticked calendar's events, and takes an unticked one's out of the meaning index.
        queue_once("calendar_sync", {"account": gdrive.MAIN})
    worker.wake()
    return info


@routes.get("/api/google/push")
def gmail_push_status():
    """Whether Gmail tells Harbour when an email arrives, and what setting that up takes."""
    return gmail_push.status()


class PushKey(BaseModel):
    key: str = Field(max_length=20_000)


def _may_set_push_up() -> None:
    if not tenant.is_owner():
        raise HTTPException(403, "only the person who runs this Harbour can set this up")


@routes.put("/api/google/push")
def set_gmail_push(body: PushKey):
    """Start hearing from Gmail, with the key that scripts/instant-email.sh printed."""
    _may_set_push_up()
    try:
        found = gmail_push.read_key(body.key)
    except gmail_push.BadKey as e:
        raise HTTPException(400, str(e)) from None
    gmail_push.save(found)
    for account in gdrive.with_service("gmail"):
        with gdrive.using(account):
            gmail_push.keep_asking(again=True)
    return gmail_push.status()


@routes.delete("/api/google/push")
def stop_gmail_push():
    """Go back to asking Gmail. What was made in Google Cloud stays there, unused."""
    _may_set_push_up()
    for user in tenant.everyone():
        with tenant.use(user):
            for account in gdrive.with_service("gmail"):
                with gdrive.using(account):
                    gmail_push.stop_asking()
    gmail_push.forget()
    return gmail_push.status()


class LabelIn(BaseModel):
    label: str = Field(max_length=200)


@routes.put("/api/google/accounts/{account}/label")
def google_account_label(account: str, body: LabelIn):
    """Name an account in your own words, such as "Work" or "Personal": the Email page shows mail by it."""
    account = account_id(account)
    with gdrive.using(account):
        gdrive.set_label(body.label)
        return _account_info(account)


@routes.delete("/api/google/accounts/{account}", status_code=204)
def google_remove_account(account: str):
    """Remove another Google account: its mail and files leave Harbour. Nothing changes in the account itself."""
    account = account_id(account)
    if not account:
        raise HTTPException(400, "the main Google account is disconnected with /api/integrations/gdrive")
    with gdrive.using(account):
        gmail_push.stop_asking()
        gmail_index.forget()
        drive_index.forget()
        for name in ("gmail_address", "gmail_skip_labels", "mail_history_seen", "mail_arrived_to", "mail_arrived", *gmail_push.SETTINGS,
                     "mail_refresh_started",
                     "mail_refreshed_at", "mail_older_read", "mail_error", "gmail_sync_started", "drive_sync_started"):
            kv_set(gdrive.key(name), None)
        gdrive.remove_account(account)
    queue_once("mail_refresh")
    worker.wake()


# Older clients still call these; they all start the one sign-in.
routes.get("/api/integrations/gdrive/connect")(google_connect)
routes.get("/api/integrations/gmail/connect")(google_connect)
routes.get("/api/integrations/calendar/connect")(google_connect)


@routes.get("/api/auth/google")
def google_sign_in(back: str = "/", poll: bool = False, app: Literal["phone", "computer"] | None = None):
    """Start signing in with Google. A browser is sent straight there; the phone and Mac apps, whose web views Google
    won't sign in, get the address to open in the system browser and a secret to wait for the result with. `app` is
    the kind of app, from one that a link can bring back to the front."""
    # Without accounts there is no one to sign in, and this must not let a stranger connect their Google
    # account to the library; connecting goes through google_connect, behind the app token.
    if not accounts.enabled():
        raise HTTPException(404, "accounts aren't on")
    if not gdrive.configured():
        raise HTTPException(400, NOT_SET_UP)
    url, started = gdrive.auth_url(back, poll=poll, app=app)
    if poll:
        return {"url": url, "poll": started.poll}
    return _with_cookie(RedirectResponse(url), SIGN_IN_COOKIE, started.nonce)


@routes.get("/api/auth/google/poll")
def google_sign_in_poll(secret: str):
    """How a sign-in finished in the phone's browser is going: `ready` once the browser shows the code to type."""
    outcome = accounts.poll_sign_in(secret)
    if outcome is None:
        raise HTTPException(404, "that sign-in has expired; start again")
    return {"ready": bool(outcome.get("ready")), "error": outcome.get("error")}


class CodeIn(BaseModel):
    secret: str
    code: str


@routes.post("/api/auth/google/code")
def google_sign_in_code(body: CodeIn):
    """Sign the phone app in with the code its browser showed after Google sign-in."""
    session = accounts.enter_code(body.secret, body.code)
    if not session:
        raise HTTPException(400, "that code isn't right")
    return set_session(JSONResponse({"ok": True}), session)


@routes.get("/api/integrations/gdrive/callback")
def gdrive_callback(request: Request, state: str, code: str | None = None, error: str | None = None):
    """Where Google sends the browser back after signing in. Signs the person in, when accounts are on, and
    starts whatever they granted."""
    pending = accounts.pending_sign_in(state)
    if not pending:
        return _page("This sign-in has expired. Start again.", status=400)
    back = gdrive.safe_back(pending["back"])
    waiting = bool(pending["poll_hash"])
    # A sign-in someone else started and sent here as a link would sign this browser in as them, or connect
    # their Google account to this library.
    # A reconnect started inside Harbour may come back in another browser (the Mac app opens Google in the system
    # browser). It still only connects the Google account of the person who started it, to their own library,
    # and signs nobody in here.
    elsewhere = not waiting and not accounts.started_here(pending, request.cookies.get(SIGN_IN_COOKIE, ""))
    if elsewhere and not pending.get("started_by"):
        accounts.end_sign_in(state)
        return _page("This sign-in was started somewhere else. Start again from Harbour.", back, 400)
    try:
        if error or not code:
            raise _SignInFailed("Google sign-in was cancelled." if error == "access_denied" else
                                f"Google sign-in failed ({error or 'no code'}).")
        if pending.get("adding"):
            return _confirm_adding(state, code, pending) if elsewhere else _finish_adding(state, code, pending, back, False)
        sign_in = _finish_auth(state, code, pending)
        user = _person_signing_in(sign_in, pending["started_by"] if elsewhere else None) if accounts.enabled() else None
        if not user and sign_in.google_id in {a["id"] for a in gdrive.extra_accounts()}:
            # Picked by mistake on Google's page, it would take the main account's place and be here twice.
            raise _SignInFailed(f"{sign_in.email} is already one of your other accounts. Sign in with your main one, or "
                                "disconnect this one first to make it your main account.")
    except _SignInFailed as e:
        accounts.fail_sign_in(state, str(e))
        return _page(str(e) + (" Go back to the Harbour app to try again." if waiting else ""), back, 400)
    _connect_library(user, sign_in)
    if waiting:
        return _ask_who_started(state, user, sign_in.email)
    accounts.end_sign_in(state)
    if elsewhere:
        return _page(f"Google is connected for {sign_in.email}. You can close this page and go back to Harbour.", back)
    resp = _back_to_app(back, "connected")
    return set_session(resp, accounts.new_session(user)) if user else resp


class _SignInFailed(Exception):
    """A sign-in that can't go on, in words for the person."""


def _finish_auth(state: str, code: str, pending: dict, **options) -> gdrive.SignIn:
    try:
        return gdrive.finish_auth(state, code, pending["code_verifier"], **options)
    except ValueError as e:
        raise _SignInFailed(str(e)) from e
    except (requests.RequestException, IndexError) as e:
        log.exception("couldn't finish Google sign-in")
        raise _SignInFailed("Couldn't reach Google. Try again.") from e


def _person_signing_in(sign_in: gdrive.SignIn, expected: str | None) -> tenant.User:
    """Who a Google sign-in is, if they may use this Harbour. `expected` is the only one it may be, if given."""
    if not (sign_in.google_id and sign_in.email and sign_in.email_verified):
        raise _SignInFailed("Google didn't say which account this is. Sign in again.")
    if not accounts.may_sign_in(sign_in.email):
        raise _SignInFailed(f"{sign_in.email} hasn't been invited to this Harbour. Ask the person who runs it to "
                            "invite you.")
    if expected and sign_in.google_id != expected:
        raise _SignInFailed("This isn't the Google account you use in Harbour. Reconnect with that one.")
    return accounts.signed_in(sign_in.google_id, sign_in.email, sign_in.name, sign_in.picture)


def _connect_library(user: tenant.User | None, sign_in: gdrive.SignIn) -> None:
    """Keep the Google connection with the person's library, made now if they are new, and start reading from it."""
    new = user is not None and not (user.dir / "recall.db").exists()
    with tenant.use(user):
        if new:
            start_library()
        granted = gdrive.save_connection(sign_in)
        if gdrive.connected():
            queue_once("drive_sync")
        # What the person unticked in Settings stays unticked when they sign in again.
        if gmail_index.enabled():
            queue_once("gmail_sync", priority=gmail_index.SYNC_PRIORITY)
        if gdrive.CONTACTS_SCOPE in granted:
            queue_once("contacts_sync", priority=-1)
    worker.wake()


def _ask_who_started(state: str, user: tenant.User | None, email: str) -> HTMLResponse:
    """For a sign-in the phone app is waiting on: its code is shown only once the person says they started it."""
    button = "Yes, sign me in" if (accounts.pending_sign_in(state) or {}).get("app") else "Yes, I started it: show the code"
    page = _sign_in_page(
        f"<p>Signed in to Google as {html.escape(email)}.</p>"
        "<p>Did you start this in the Harbour app on your own phone or computer? If someone sent you this link, stop here "
        "and close this page.</p>"
        + _confirm_form("/api/auth/google/reveal", button, state=state))
    return _with_cookie(page, SIGN_IN_COOKIE, accounts.await_reveal(state, user))


def _confirm_adding(state: str, code: str, pending: dict) -> HTMLResponse:
    """Adding an account, finished in another browser (the Mac app's): only go on once the person says they started
    it, so a link someone sent them can't add their Google account to that person's Harbour."""
    owner = accounts.get_user(pending["started_by"])
    whose = f" for {owner.email}" if owner else ""
    return _sign_in_page(
        f"<p>Add this Google account to Harbour{html.escape(whose)}?</p>"
        "<p>Only go on if you started this in your own Harbour. If someone sent you this link, close this page.</p>"
        + _confirm_form("/api/integrations/gdrive/callback", "Yes, add it", state=state, code=code))


@routes.post("/api/integrations/gdrive/callback")
def gdrive_callback_confirmed(state: str = Form(...), code: str = Form(...)):
    """Adding another Google account, confirmed in a browser other than the one that started it."""
    pending = accounts.pending_sign_in(state)
    if not pending or not pending.get("adding") or not pending.get("started_by"):
        return _page("This sign-in has expired. Start again.", status=400)
    return _finish_adding(state, code, pending, gdrive.safe_back(pending["back"]), elsewhere=True)


def _finish_adding(state: str, code: str, pending: dict, back: str, elsewhere: bool) -> Response:
    """Keep another Google account for the person who started adding it, and start reading what it allows."""
    try:
        sign_in = _finish_auth(state, code, pending, add=True)
        if not (sign_in.google_id and sign_in.email):
            raise _SignInFailed("Google didn't say which account this is. Try again.")
        user = accounts.get_user(pending["started_by"] or "") if accounts.enabled() else None
        if accounts.enabled() and not user:
            raise _SignInFailed("Sign in to Harbour first, then add the account from Settings.")
        _add_to_library(user, sign_in)
    except _SignInFailed as e:
        accounts.end_sign_in(state)
        return _page(str(e), back, 400)
    worker.wake()
    accounts.end_sign_in(state)
    if elsewhere:
        return _page(f"{sign_in.email} is added. You can close this page and go back to Harbour.", back)
    return _back_to_app(back, "added")


def _add_to_library(user: tenant.User | None, sign_in: gdrive.SignIn) -> None:
    with tenant.use(user):
        try:
            account = gdrive.add_account(sign_in)
        except gdrive.SameAccount as e:
            raise _SignInFailed(str(e)) from e
        with gdrive.using(account):
            if gdrive.gmail_granted():
                queue_once("gmail_sync", priority=gmail_index.SYNC_PRIORITY)
            if gdrive.connected():
                queue_once("drive_sync")
            queue_once("mail_refresh")
        if account in gcal.accounts():
            # Its events are searchable straight away, not after the next hourly calendar sync.
            queue_once("calendar_sync", {"account": gdrive.MAIN})


def _back_to_app(back: str, outcome: str) -> RedirectResponse:
    resp = RedirectResponse(back + ("&" if "?" in back else "?") + f"google={outcome}")
    resp.delete_cookie(SIGN_IN_COOKIE, path="/api")
    return resp


def _confirm_form(action: str, button: str, **fields: str) -> str:
    hidden = "".join(f'<input type="hidden" name="{name}" value="{html.escape(value)}">' for name, value in fields.items())
    return (f'<form method="post" action="{action}">{hidden}'
            f'<button style="font:inherit;padding:.6rem 1.4rem;border-radius:.5rem">{button}</button></form>')


def _sign_in_page(body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<body style="font:16px system-ui;max-width:28rem;margin:15vh auto;padding:0 1.5rem;text-align:center">'
        + body, status_code=status)


# What opens the app with a code. The computer apps already open a search from a link, so the ones people have need no
# update; the sign-in screen (Login.tsx) takes the code from it.
RETURN_LINKS = {"phone": "harbour://signed-in?code=", "computer": "recall://search?q=sign-in:"}


@routes.post("/api/auth/google/reveal")
def google_sign_in_reveal(request: Request, state: str = Form(...)):
    """Give the phone app's code to the browser that signed in, once the person says they started it: as a link that
    opens the app with it, where the app has one, and to type."""
    pending = accounts.pending_sign_in(state)
    code = accounts.reveal_code(state, request.cookies.get(SIGN_IN_COOKIE, ""))
    if not code:
        return _page("This sign-in has expired. Start again in the Harbour app.", status=400)
    # The link carries the code and no more, and the code only works together with the secret that the app which
    # started this holds. So it does nothing in another person's Harbour, or in another app that takes the link.
    link = RETURN_LINKS.get((pending or {}).get("app") or "", "")
    resp = _sign_in_page(
        (f'<meta http-equiv="refresh" content="0;url={link}{code}">'
         "<p>You’re signed in to Google. Now go back to Harbour.</p>"
         f'<p><a href="{link}{code}" style="display:inline-block;padding:.7rem 1.6rem;border-radius:.6rem;'
         'background:#6d5dfc;color:#fff;text-decoration:none;font-weight:600">Open Harbour</a></p>'
         '<p style="margin-top:2.5rem">If it doesn’t open, type this code into the Harbour app:</p>' if link else
         "<p>Type this code into the Harbour app:</p>") +
        f'<p style="font:600 1.8rem ui-monospace,monospace;letter-spacing:.1em">{code}</p>'
        '<p style="color:#888;font-size:14px">Never read or send this code to anyone. Whoever has it can get into '
        "your Harbour.</p>")
    resp.delete_cookie(SIGN_IN_COOKIE, path="/api")
    return resp


module = Module(name="google", routes=routes)
