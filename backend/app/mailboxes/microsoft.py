"""Signing in to Microsoft, and asking Microsoft Graph for things as the account in effect.

Two ways in. With an app registered as a public client, the person types a code on Microsoft's page, which works
whatever address Harbour has. With one that has a secret, Microsoft sends them back to this server.

A sign-in lasts 90 days from its last use, and each use gives a new one that replaces it, so it is saved every time.
"""

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode

import requests

from .. import tenant
from ..config import get_settings
from ..db import kv_set
from ..importers import gdrive
from . import connected
from .pace import Pace, someone_waits

log = logging.getLogger(__name__)

KIND = "ms"
WHO = "Microsoft"
# The app Harbour's maker registered with Microsoft, so nobody else has to. It names Harbour and isn't a secret: signing in
# with it still takes a person typing a code at Microsoft, and only that person's Harbour gets what comes back.
SHIPPED_CLIENT_ID = "1c8eec86-fccd-4d48-9580-411fb5497efd"
GRAPH = "https://graph.microsoft.com/v1.0"
# "common" takes both personal accounts and those of an organisation.
LOGIN = "https://login.microsoftonline.com/common/oauth2/v2.0"
SCOPES = ["https://graph.microsoft.com/Mail.ReadWrite", "https://graph.microsoft.com/Mail.Send",
          "https://graph.microsoft.com/User.Read", "offline_access"]
CLIENT_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
# Microsoft allows 10,000 requests in 10 minutes for a mailbox, and four at once.
AT_ONCE = 4
PER_SECOND = 12
WAITS = [2, 5, 15, 30, 60, 60]
# Longer than anyone waits for a page.
LONGEST_WAIT = 300
SIGNED_OUT = {"invalid_grant", "interaction_required", "consent_required", "login_required"}


class CantSignIn(Exception):
    """A sign-in that can't go on, in words for the person."""


# ---------- the app registered with Microsoft ----------


def _client_file():
    return get_settings().data_dir / "microsoft-client.json"


def _pasted() -> tuple[str, str] | None:
    try:
        saved = json.loads(_client_file().read_text())
        return saved["client_id"], saved.get("client_secret") or ""
    except (OSError, ValueError, KeyError, TypeError):
        return None


def client() -> tuple[str, str] | None:
    """The ID and secret (which may be empty) of the app people sign in through: from the environment, else as pasted in
    Settings, else Harbour's own."""
    s = get_settings()
    if s.microsoft_client_id:
        return s.microsoft_client_id, s.microsoft_client_secret or ""
    return _pasted() or ((SHIPPED_CLIENT_ID, "") if SHIPPED_CLIENT_ID else None)


def client_from_environment() -> bool:
    return bool(get_settings().microsoft_client_id)


def save_client(client_id: str, client_secret: str) -> None:
    path = _client_file()
    # Only this computer's user may read it, from the moment it exists.
    fresh = path.with_suffix(".new")
    fresh.unlink(missing_ok=True)
    with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump({"client_id": client_id, "client_secret": client_secret}, f)
    fresh.replace(path)


def forget_client() -> None:
    """Go back to Harbour's own app. Accounts signed in through the other go on with it, as each keeps its app's
    ID, unless that one had a secret: those are asked to sign in again."""
    _client_file().unlink(missing_ok=True)


def own_client() -> bool:
    return _pasted() is not None


def configured() -> bool:
    return client() is not None


# ---------- signing in ----------


@dataclass
class Pending:
    """A sign-in under way. Kept in memory with the library of whoever started it, so nobody else can finish it."""

    until: float
    device_code: str = ""
    every: float = 5
    asked_at: float = 0
    verifier: str = ""
    back: str = "/"
    client: tuple[str, str] = ("", "")
    lock: threading.Lock = field(default_factory=threading.Lock)


MOST_PENDING = 5


def _pending() -> dict[str, Pending]:
    found = tenant.state("microsoft_sign_ins", dict)
    for key in [k for k, p in list(found.items()) if p.until < time.time()]:
        found.pop(key, None)
    return found


def _keep(pending: Pending) -> str:
    waiting = _pending()
    while len(waiting) >= MOST_PENDING:
        waiting.pop(next(iter(waiting)), None)
    key = secrets.token_urlsafe(24)
    waiting[key] = pending
    return key


class SignInDown(gdrive.DriveError):
    """Microsoft's sign-in couldn't be asked, so nothing that needed it was done."""


def _login(path: str, data: dict) -> tuple[int, dict]:
    try:
        reply = requests.post(f"{LOGIN}/{path}", data=data, timeout=30, allow_redirects=False)
        said = reply.json()
    except requests.RequestException as e:
        # Not the exception's own words, which can hold what was sent.
        raise SignInDown(f"Outlook API 503: couldn't reach Microsoft ({type(e).__name__})") from None
    except ValueError:
        raise SignInDown(f"Outlook API {max(reply.status_code, 500)}: Microsoft's sign-in isn't answering") from None
    return reply.status_code, said if isinstance(said, dict) else {}


def _why(said: dict) -> str:
    """Microsoft's refusal, in words for the person."""
    about = str(said.get("error_description") or said.get("error") or "")
    code = m[0] if (m := re.search(r"AADSTS\d+", about)) else ""
    if code in ("AADSTS65001", "AADSTS90094", "AADSTS90097", "AADSTS900941"):
        return ("Your organisation only lets its administrators connect apps like Harbour. Ask your IT team to approve it, "
                "or connect a personal account.")
    if code in ("AADSTS53003", "AADSTS530036", "AADSTS50199"):
        return "Your organisation doesn't allow signing in this way. Ask your IT team, or connect a personal account."
    if code in ("AADSTS700016", "AADSTS900023"):
        return "Microsoft doesn't know the app ID set in Harbour. Check it in Settings."
    if code == "AADSTS70002":
        return ("The app registered with Microsoft doesn't allow signing in with a code yet. Turn on \"Allow public client flows\" "
                "under its Authentication settings.")
    if code == "AADSTS7000218":
        return "Microsoft wants the app's secret. Add it in Settings, or allow public client flows for the app."
    if code in ("AADSTS7000215", "AADSTS7000222"):
        return "Microsoft refused the app's secret: it's wrong, or it has run out. Make a new one and add it in Settings."
    if said.get("error") in ("authorization_declined", "access_denied"):
        return "Sign-in was cancelled."
    if said.get("error") in ("expired_token", "bad_verification_code"):
        return "That code has run out. Start again."
    return f"Microsoft wouldn't sign you in ({code or said.get('error') or 'no reason given'})."


def start(back: str) -> dict:
    """Begin a sign-in: {id, code, url} to type a code at that address, or {url} to go to and come back from."""
    ours = client()
    if not ours:
        raise CantSignIn("Outlook isn't set up on this Harbour yet.")
    client_id, client_secret = ours
    if client_secret:
        verifier = secrets.token_urlsafe(48)
        state = _keep(Pending(until=time.time() + 900, verifier=verifier, back=back, client=ours))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        return {"url": f"{LOGIN}/authorize?" + urlencode({
            "client_id": client_id, "response_type": "code", "redirect_uri": redirect_uri(), "response_mode": "query",
            "scope": " ".join(SCOPES), "state": state, "prompt": "select_account",
            "code_challenge": challenge, "code_challenge_method": "S256"})}
    status, said = _login("devicecode", {"client_id": client_id, "scope": " ".join(SCOPES)})
    if status != 200 or not said.get("device_code"):
        raise CantSignIn(_why(said))
    url = str(said.get("verification_uri") or "")
    if not url.startswith("https://"):
        raise CantSignIn("Microsoft's sign-in isn't answering. Try again.")
    lasts = min(float(said.get("expires_in") or 900), 1800)
    key = _keep(Pending(until=time.time() + lasts, device_code=said["device_code"],
                        every=max(float(said.get("interval") or 5), 1), client=ours))
    return {"id": key, "code": said["user_code"], "url": url}


def redirect_uri() -> str:
    return get_settings().public_url.rstrip("/") + "/api/mailboxes/outlook/callback"


def finish_with_code(key: str) -> str | None:
    """See whether the code has been typed. Returns the account's id once it has, None while waiting."""
    pending = _pending().get(key)
    if not pending or not pending.device_code:
        raise CantSignIn("That code has run out. Start again.")
    with pending.lock:
        # Two windows asking about the same code: the first one finished it.
        if key not in _pending():
            raise CantSignIn("That code has been used. Start again if the account isn't here.")
        # Microsoft gives up on an app that asks more often than it said.
        if time.time() - pending.asked_at < pending.every:
            return None
        pending.asked_at = time.time()
        status, said = _login("token", {"client_id": pending.client[0], "device_code": pending.device_code,
                                        "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
        if said.get("error") == "authorization_pending":
            return None
        if said.get("error") == "slow_down":
            pending.every += 5
            return None
        _pending().pop(key, None)
        if status != 200:
            raise CantSignIn(_why(said))
        return _connect(said, pending.client)


def finish_with_redirect(state: str, code: str | None, error: str | None, description: str | None) -> tuple[str, str]:
    """Microsoft sent the person back. Returns the account's id, and where in Harbour they came from."""
    pending = _pending().pop(state, None)
    if not pending or not pending.verifier:
        raise CantSignIn("This sign-in has expired, or was started somewhere else. Start again from Harbour.")
    if error or not code:
        raise CantSignIn(_why({"error": error, "error_description": description}))
    status, said = _login("token", {
        "client_id": pending.client[0], "client_secret": pending.client[1], "grant_type": "authorization_code",
        "code": code, "redirect_uri": redirect_uri(), "code_verifier": pending.verifier, "scope": " ".join(SCOPES)})
    if status != 200:
        raise CantSignIn(_why(said))
    return _connect(said, pending.client), pending.back


def _granted(said: dict) -> list[str]:
    """What was allowed. Microsoft names its permissions with or without the address in front."""
    return sorted({s.rsplit("/", 1)[-1].lower() for s in str(said.get("scope") or "").split()})


def _connect(said: dict, ours: tuple[str, str]) -> str:
    if not said.get("access_token") or not said.get("refresh_token"):
        raise CantSignIn("Microsoft didn't let Harbour stay signed in. Try again and allow everything it asks for.")
    granted = _granted(said)
    if not {"mail.readwrite", "mail.read"} & set(granted):
        raise CantSignIn("Microsoft didn't give Harbour access to your email. Try again and allow everything it asks for.")
    try:
        reply = requests.get(f"{GRAPH}/me", params={"$select": "id,mail,userPrincipalName,displayName"}, timeout=30,
                             headers={"Authorization": f"Bearer {said['access_token']}"}, allow_redirects=False)
        me = reply.json() if reply.status_code == 200 else {}
    except (requests.RequestException, ValueError):
        me = {}
    if not isinstance(me, dict) or not me.get("id"):
        raise CantSignIn("Microsoft didn't say which account this is. Try again.")
    email = me.get("mail") or me.get("userPrincipalName") or ""
    account = connected.account_id(KIND, me["id"])
    with gdrive.using(account):
        with _lock_of_account():
            connected.add(account, "outlook", email, me.get("displayName") or "", {
                "refresh_token": said["refresh_token"], "scopes": granted, "client_id": ours[0]})
            _tokens()[account] = _Token(said["access_token"], _runs_out(said))
    return account


# ---------- tokens ----------


@dataclass
class _Token:
    value: str
    until: float


def _runs_out(said: dict) -> float:
    return time.time() + float(said.get("expires_in") or 3600) - 300


def _tokens() -> dict[str, _Token]:
    return tenant.state("microsoft_tokens", dict)


_locks: dict[tuple[str, str], threading.Lock] = {}
_locks_lock = threading.Lock()


def _lock_of_account() -> threading.Lock:
    with _locks_lock:
        return _locks.setdefault((tenant.key(), gdrive.current()), threading.Lock())


def forget() -> None:
    """Remove the account in effect. A renewal under way finishes first, so its sign-in isn't written back afterwards."""
    with _lock_of_account():
        connected.remove(gdrive.current())
        _tokens().pop(gdrive.current(), None)
        tenant.state("microsoft_lanes", dict).pop(gdrive.current(), None)


def token(refused: str | None = None) -> str:
    """A token to ask with, renewed when it runs out, or when Microsoft `refused` this one."""
    account = gdrive.current()
    with _lock_of_account():
        have = _tokens().get(account)
        if have and have.value != refused and have.until > time.time():
            return have.value
        kept = connected.secret()
        if not kept.get("refresh_token"):
            raise connected.signed_out(WHO)
        ours = client()
        # Only the app that was signed in to can renew it.
        client_id = kept.get("client_id") or (ours[0] if ours else "")
        client_secret = ours[1] if ours and ours[0] == client_id else ""
        status, said = _login("token", {
            "client_id": client_id, "grant_type": "refresh_token", "refresh_token": kept["refresh_token"],
            "scope": " ".join(SCOPES), **({"client_secret": client_secret} if client_secret else {})})
        if status != 200 or not said.get("access_token"):
            if said.get("error") in SIGNED_OUT:
                log.info("outlook: Microsoft refused to renew a sign-in (%s)", said.get("error"))
                raise connected.signed_out(WHO)
            if status == 429 or status >= 500 or said.get("error") == "temporarily_unavailable":
                raise SignInDown("Outlook API 503: Microsoft's sign-in isn't answering")
            raise gdrive.DriveError(f"Outlook API {status}: {_why(said)}")
        # Kept before it's used: the one it replaces may not work again.
        if connected.get(account):
            connected.save_secret({**kept, "client_id": client_id, "refresh_token": said.get("refresh_token") or kept["refresh_token"],
                                   "scopes": _granted(said) or kept.get("scopes") or []})
        _tokens()[account] = _Token(said["access_token"], _runs_out(said))
        return said["access_token"]


def works_again() -> bool:
    """Whether Microsoft takes the saved sign-in of an account it had refused after all. Unmarks the account if so."""
    try:
        token(refused=_tokens().get(gdrive.current(), _Token("", 0)).value)
    except (gdrive.DriveError, requests.RequestException):
        return False
    kv_set(gdrive.key("gdrive_error"), None)
    return True


def scopes() -> set[str]:
    return set(connected.secret().get("scopes") or [])


# ---------- asking Graph ----------


class _Lane:
    """What an account's calls share, so together they stay within what Microsoft allows."""

    def __init__(self) -> None:
        self.at_once = threading.BoundedSemaphore(AT_ONCE)
        self.pace = Pace(PER_SECOND, slowest=1)


def _lane() -> _Lane:
    return tenant.state("microsoft_lanes", dict).setdefault(gdrive.current(), _Lane())


_local = threading.local()


def _session() -> requests.Session:
    # One for each thread: a session isn't safe to share. It holds no sign-in, so any account may use it.
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
        _local.session.trust_env = True
    return _local.session


def _again_after(reply: requests.Response, otherwise: float) -> float:
    try:
        return min(max(float(reply.headers.get("Retry-After") or otherwise), 1), LONGEST_WAIT)
    except ValueError:
        return otherwise


def _message(reply: requests.Response) -> str:
    try:
        error = reply.json()["error"]
        return f"{error.get('code') or ''}: {error.get('message') or ''}".strip(": ")[:500]
    except (ValueError, KeyError, TypeError, AttributeError):
        return "Outlook isn't answering properly"


def call(method: str, path: str, *, once: bool = False, prefer: tuple[str, ...] = (), **kwargs) -> requests.Response:
    """Ask Graph, waiting and trying again when it says to slow down or is out of order. With `once`, only a refusal
    that is certain not to have been acted on is tried again: for what mustn't happen twice."""
    url = path if path.startswith("https://") else GRAPH + path
    # The sign-in goes to Graph and nowhere else, whatever an answer or a page's marker says comes next.
    if not url.startswith(GRAPH + "/"):
        raise gdrive.DriveError("Outlook API 400: that isn't an address of Microsoft Graph")
    headers = {"Prefer": ", ".join(('IdType="ImmutableId"', *prefer)), **kwargs.pop("headers", {})}
    timeout = kwargs.pop("timeout", 60)
    lane, ahead = _lane(), someone_waits()
    waits = WAITS[:2] if ahead else WAITS
    refused = None
    attempt = 0
    while True:
        lane.pace.wait(1, ahead)
        using = token(refused)
        with lane.at_once:
            reply = _session().request(method, url, timeout=timeout, allow_redirects=False,
                                       headers={**headers, "Authorization": f"Bearer {using}"}, **kwargs)
        if reply.status_code < 300:
            lane.pace.went_well()
            return reply
        if reply.status_code == 401 and refused is None:
            # Taken back before its time. A new one is asked for once.
            refused = using
            continue
        if reply.status_code == 401:
            raise connected.signed_out(WHO)
        busy = reply.status_code == 429 or (reply.status_code in (502, 503, 504) and not once)
        pause = _again_after(reply, waits[min(attempt, len(waits) - 1)])
        if busy and attempt < len(waits) and not (ahead and pause > 20):
            lane.pace.slow_down(pause)
            log.info("outlook: asked to slow down for %.0f seconds", pause)
            if ahead:
                time.sleep(pause)
            attempt += 1
            continue
        raise gdrive.DriveError(f"Outlook API {reply.status_code}: {_message(reply)}")


def get(path: str, prefer: tuple[str, ...] = (), **params) -> dict:
    return call("GET", path, params=params or None, prefer=prefer).json()
