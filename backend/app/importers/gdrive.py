"""Google Drive connection: OAuth and a small client for the Drive v3 REST API.

Requests go through google-auth's AuthorizedSession rather than googleapiclient, whose HTTP layer
isn't thread-safe, because the worker threads and API requests all talk to Drive at once.
"""

import base64
import contextvars
import io
import json
import os
import re
import threading
from contextlib import contextmanager
from pathlib import Path
from dataclasses import dataclass
from collections.abc import Callable
from typing import Iterator

from .. import tenant
from ..config import get_settings
from ..db import kv_get, kv_set

# Google may grant scopes in a different order or include ones granted earlier; that isn't an error.
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")

READ_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
# Lets Harbour create its backup folder and manage only the files it created there.
FILE_SCOPE = "https://www.googleapis.com/auth/drive.file"
# Lets Harbour do in Drive what the person asks for there: add, rename, move, share, edit and trash files.
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive"
SCOPES = [READ_SCOPE, FILE_SCOPE]
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
# Lets the Email page archive, mark, label and send mail, and move it to the trash. It can't delete mail for good.
GMAIL_MODIFY_SCOPE = "https://www.googleapis.com/auth/gmail.modify"
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events"
CONTACTS_SCOPE = "https://www.googleapis.com/auth/contacts.readonly"
# Lets Harbour save the people added in it to Google Contacts, and keep them in step. It reads everyone else.
CONTACTS_WRITE_SCOPE = "https://www.googleapis.com/auth/contacts"
OTHER_CONTACTS_SCOPE = "https://www.googleapis.com/auth/contacts.other.readonly"
# Everything Harbour uses, asked for in one sign-in. Google shows a box for each, and anything unticked can be
# granted later by connecting again.
ALL_SCOPES = [*SCOPES, DRIVE_SCOPE, GMAIL_SCOPE, GMAIL_MODIFY_SCOPE, CALENDAR_SCOPE, CONTACTS_SCOPE,
              CONTACTS_WRITE_SCOPE, OTHER_CONTACTS_SCOPE]
# Another account added for its mail, files and calendar. Contacts and the Drive backup stay with the main account.
EXTRA_SCOPES = [READ_SCOPE, DRIVE_SCOPE, GMAIL_SCOPE, GMAIL_MODIFY_SCOPE, CALENDAR_SCOPE]
# Who is signing in: their Google account id, email and name.
IDENTITY_SCOPES = ["openid", "https://www.googleapis.com/auth/userinfo.email",
                   "https://www.googleapis.com/auth/userinfo.profile"]

API = "https://www.googleapis.com/drive/v3"
UPLOAD_API = "https://www.googleapis.com/upload/drive/v3"
FOLDER = "application/vnd.google-apps.folder"


# ---------- several Google accounts ----------
#
# The Google account someone signs in to Harbour with is the main one, "" here. They can add others, each with Gmail,
# Drive and Calendar ticked or not. Every call below goes to the account in effect: `using(id)` sets it for a block,
# and jobs carry it in their payload. Settings of the main account keep their old names; another account's are
# suffixed "@<its Google id>" by `key`.

MAIN = ""
SERVICES = ("gmail", "drive", "calendar")
# Scopes another account is asked for: no Contacts, and no Drive backup, which belong to the main account.
_account: contextvars.ContextVar[str] = contextvars.ContextVar("google_account", default=MAIN)


def current() -> str:
    return _account.get()


@contextmanager
def using(account: str | None):
    """Talk to this Google account, and read and write its settings, inside the block."""
    token = _account.set(account or MAIN)
    try:
        yield
    finally:
        _account.reset(token)


def key(name: str, account: str | None = None) -> str:
    """A setting's name for the account in effect (or `account`)."""
    account = current() if account is None else account
    return f"{name}@{account}" if account else name


def extra_accounts() -> list[dict]:
    """The other Google accounts added, as {id, email, name, picture}."""
    return json.loads(kv_get("google_accounts") or "[]")


def account_ids() -> list[str]:
    """Every connected account, the main one first if it is connected."""
    main = [MAIN] if kv_get("gdrive_credentials") is not None else []
    return main + [a["id"] for a in extra_accounts()]


def email_of(account: str | None = None) -> str:
    account = current() if account is None else account
    if account:
        return next((a["email"] for a in extra_accounts() if a["id"] == account), "") or kv_get(key("gmail_address", account)) or ""
    return kv_get("google_email") or kv_get("gmail_address") or ""


LABEL_MAX = 30


def label_of(account: str | None = None) -> str:
    """The person's own name for an account, such as "Work" or "Personal": empty until they give one."""
    return kv_get(key("account_label", account)) or ""


def set_label(label: str, account: str | None = None) -> str:
    label = " ".join(label.split())[:LABEL_MAX]
    kv_set(key("account_label", account), label or None)
    return label


def service_on(service: str, account: str | None = None) -> bool:
    """Whether the person has left this service ticked for the account. Ticked unless they unticked it."""
    return kv_get(key(f"{service}_off", account)) is None


def service_scope(service: str) -> str:
    return {"gmail": GMAIL_SCOPE, "drive": READ_SCOPE, "calendar": CALENDAR_SCOPE}[service]


def service_ready(service: str, account: str | None = None) -> bool:
    """Ticked, and Google allowed it."""
    return service_on(service, account) and service_scope(service) in granted_scopes(account)


def with_service(service: str) -> list[str]:
    """The accounts whose information Harbour may use for this service."""
    return [a for a in account_ids() if service_ready(service, a)]


class DriveError(RuntimeError):
    pass


class NotConnected(DriveError):
    pass


# Google's "try again later" answers. Drive and Gmail word rate limits as 403s about quotas.
TRANSIENT = re.compile(r"API (?:429|50[0234])\b|rate ?limit|backend ?error|internal error|quota exceeded"
                       r"|too many concurrent", re.IGNORECASE)
STORAGE_FULL = re.compile(r"storage ?quota|storageQuotaExceeded", re.IGNORECASE)


API_OFF = re.compile(r"has not been used in project|API has not been used|is disabled|SERVICE_DISABLED", re.IGNORECASE)
NO_SCOPE = re.compile(r"insufficient (?:authentication )?scopes?|ACCESS_TOKEN_SCOPE_INSUFFICIENT", re.IGNORECASE)
SIGNED_OUT = re.compile(r"API 401\b|invalid_grant|invalid credentials|refused the saved connection", re.IGNORECASE)
UNREACHABLE = re.compile(r"Max retries exceeded|Failed to establish|NameResolution|nodename nor servname|timed out"
                         r"|Connection (?:aborted|reset|refused)", re.IGNORECASE)


def explain(message: str, service: str = "Google Drive") -> dict:
    """A Google failure in words Settings can show, with what to do about it: {text, link, reconnect}."""
    if API_OFF.search(message):
        link = re.search(r"https://console\.developers\.google\.com/\S+?project=\d+", message)
        return {"text": f"The {service} API is turned off in your Google Cloud project. Turn it on, wait a few "
                        "minutes, then press Sync now.", "link": link[0] if link else None, "reconnect": False}
    if NO_SCOPE.search(message):
        return {"text": f"Google didn't give Harbour access to {service}. Reconnect and tick the {service} box.",
                "link": None, "reconnect": True}
    if SIGNED_OUT.search(message):
        return {"text": "Google signed Harbour out. Reconnect to carry on.", "link": None, "reconnect": True}
    if STORAGE_FULL.search(message):
        return {"text": "Your Google Drive is full. Free up space and the backup carries on by itself.",
                "link": "https://one.google.com/storage", "reconnect": False}
    if UNREACHABLE.search(message):
        return {"text": "Couldn't reach Google. Harbour tries again by itself once the connection is back.",
                "link": None, "reconnect": False}
    if TRANSIENT.search(message):
        return {"text": f"{service} asked Harbour to slow down. It carries on by itself in a few minutes, from where "
                        "it got to.", "link": None, "reconnect": False}
    return {"text": plain(message), "link": None, "reconnect": False}


def passing(message: str) -> bool:
    """Whether a failure, by its message, is one that clears up without the person doing anything."""
    if any(p.search(message) for p in (API_OFF, NO_SCOPE, SIGNED_OUT, STORAGE_FULL)):
        return False
    return bool(UNREACHABLE.search(message) or TRANSIENT.search(message))


def needs_reconnect(message: str) -> bool:
    """Whether only connecting Google again will help: a permission is missing, or the sign-in no longer works."""
    return bool(NO_SCOPE.search(message) or SIGNED_OUT.search(message))


def plain(message: str) -> str:
    """An error without the exception name and API status code in front."""
    message = re.sub(r"^[A-Z]\w*(?:Error|Exception|NotConnected): ", "", message.strip())
    return re.sub(r"^[^:]{1,80} API \d{3}: ", "", message)


def is_transient(e: BaseException) -> bool:
    """Whether trying again later may work: an outage, a dropped connection or a rate limit, rather than a refusal
    or a problem with the file itself."""
    import requests
    from google.auth.exceptions import TransportError

    if isinstance(e, (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError,
                      TransportError)):
        return True
    if isinstance(e, NotConnected) or not isinstance(e, DriveError):
        return False
    return bool(TRANSIENT.search(str(e))) and not STORAGE_FULL.search(str(e))


def _client_file():
    # Beside the libraries rather than in one: it is needed to sign in, before anyone's library is known.
    return get_settings().data_dir / "google-client.json"


def client() -> tuple[str, str] | None:
    """The ID and secret of the Google Cloud client Harbour signs in through: from the environment, else as pasted
    in Settings."""
    s = get_settings()
    if s.google_client_id and s.google_client_secret:
        return s.google_client_id, s.google_client_secret
    try:
        saved = json.loads(_client_file().read_text())
        return saved["client_id"], saved["client_secret"]
    except (OSError, ValueError, KeyError):
        return None


def client_from_settings_page() -> bool:
    s = get_settings()
    return not (s.google_client_id and s.google_client_secret) and client() is not None


def save_client(client_id: str, client_secret: str) -> None:
    path = _client_file()
    # Only this computer's user may read it, from the moment it exists.
    fresh = path.with_suffix(".new")
    fresh.unlink(missing_ok=True)
    with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump({"client_id": client_id, "client_secret": client_secret}, f)
    fresh.replace(path)


def configured() -> bool:
    return client() is not None


def _redirect_uri() -> str:
    return get_settings().public_url.rstrip("/") + "/api/integrations/gdrive/callback"


def _flow(state: str | None = None, code_verifier: str | None = None, scopes: list[str] | None = None):
    from google_auth_oauthlib.flow import Flow

    client_id, client_secret = client() or ("", "")
    config = {
        "web": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [_redirect_uri()],
        }
    }
    return Flow.from_client_config(
        config, scopes=scopes or SCOPES, state=state, redirect_uri=_redirect_uri(), code_verifier=code_verifier,
    )


def safe_back(back: str | None) -> str:
    """A page on this site to return to; anything that could lead elsewhere ("//host", "/\\host") is refused."""
    from urllib.parse import urlsplit

    if not back or not back.startswith("/") or back.startswith("//") or "\\" in back or urlsplit(back).netloc:
        return "/settings"
    return back


def auth_url(back: str = "/settings", poll: bool = False, started_by: str | None = None, add: bool = False,
             email: str = "", app: str | None = None):
    """Google's sign-in page, asking for everything at once: who the person is, and Drive, Gmail, Calendar and
    Contacts. `back` is the page to return to afterwards. With `add`, it adds another Google account instead,
    asking for Gmail, Drive and Calendar and letting the person pick which account. `email` is the account to sign in
    to again, which Google then offers rather than whichever it last used. Returns the address and what
    accounts.start_sign_in gave back: the nonce for this browser's cookie, and with `poll` the app's secret and
    code. `app` is the kind of app waiting, if a link can bring it back."""""
    from .. import accounts

    scopes = [*IDENTITY_SCOPES, *(EXTRA_SCOPES if add else ALL_SCOPES)]
    flow = _flow(scopes=scopes)
    # Another account must be picked, not the one already signed in to Google in this browser.
    choose = add and not email
    url, state = flow.authorization_url(access_type="offline", prompt="select_account consent" if choose else "consent",
                                        include_granted_scopes="true", **({"login_hint": email} if email else {}))
    return url, accounts.start_sign_in(state, flow.code_verifier, safe_back(back), poll, started_by, add=add, app=app)


@dataclass
class SignIn:
    credentials: dict
    google_id: str
    email: str
    email_verified: bool
    name: str
    picture: str | None


def finish_auth(state: str, code: str, code_verifier: str | None, add: bool = False) -> SignIn:
    """Trade Google's code for the connection and who it belongs to. Nothing is saved yet."""
    flow = _flow(state=state, code_verifier=code_verifier, scopes=[*IDENTITY_SCOPES, *(EXTRA_SCOPES if add else ALL_SCOPES)])
    from oauthlib.oauth2.rfc6749.errors import OAuth2Error

    try:
        flow.fetch_token(code=code)
    except OAuth2Error as e:
        # An expired or already used code, most often: the user can just connect again.
        raise ValueError(f"Google refused the sign-in ({e.error or e.description}); start the connection again") from None
    saved = json.loads(flow.credentials.to_json())
    # The credentials list the scopes asked for, but Google lets the user untick some (Gmail, say); keep the
    # ones the token actually carries.
    granted = flow.oauth2session.token.get("scope")
    if granted:
        saved["scopes"] = sorted(granted.split() if isinstance(granted, str) else granted)
    who = _identity(flow.oauth2session.token.get("id_token"))
    return SignIn(credentials=saved, google_id=who.get("sub", ""), email=who.get("email", ""),
                  email_verified=bool(who.get("email_verified")), name=who.get("name", ""),
                  picture=who.get("picture"))


def _identity(id_token: str | None) -> dict:
    """The claims in the ID token Google sent with the connection. It came straight from Google's token endpoint
    over TLS, which OpenID Connect accepts in place of checking its signature; it must still be meant for us."""
    if not id_token:
        return {}
    payload = id_token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    if claims.get("aud") != (client() or ("",))[0] or claims.get("iss") not in (
            "https://accounts.google.com", "accounts.google.com"):
        raise ValueError("Google's answer wasn't meant for this app; start the connection again")
    return claims


def save_connection(sign_in: SignIn) -> set[str]:
    """Keep the connection as the current person's main Google account. Returns the scopes it carries."""
    with using(MAIN):
        kv_set("gdrive_credentials", json.dumps(sign_in.credentials))
        kv_set("gdrive_error", None)
        if sign_in.email:
            kv_set("google_email", sign_in.email)
        _reset()
        return granted_scopes()


class SameAccount(ValueError):
    """The Google account being added is the main one."""


def add_account(sign_in: SignIn) -> str:
    """Keep the connection as another Google account, or refresh one added before. Returns its id."""
    account = sign_in.google_id
    if not account:
        raise ValueError("Google didn't say which account this is. Try again.")
    main_email = email_of(MAIN).lower()
    if main_email and sign_in.email.lower() == main_email:
        raise SameAccount(f"{sign_in.email} is already your main Google account.")
    found = [a for a in extra_accounts() if a["id"] != account]
    found.append({"id": account, "email": sign_in.email, "name": sign_in.name, "picture": sign_in.picture})
    kv_set("google_accounts", json.dumps(found))
    with using(account):
        kv_set(key("gdrive_credentials"), json.dumps(sign_in.credentials))
        kv_set(key("gdrive_error"), None)
        _reset()
    return account


def remove_account(account: str) -> None:
    """Forget another Google account's connection. What it brought into Harbour is dropped by the caller."""
    kv_set("google_accounts", json.dumps([a for a in extra_accounts() if a["id"] != account]) or None)
    with using(account):
        for name in ("gdrive_credentials", "gdrive_error", "gdrive_asked_again", "account_label", *(f"{s}_off" for s in SERVICES)):
            kv_set(key(name), None)
        _reset()


def disconnect() -> None:
    kv_set(key("gdrive_credentials"), None)
    kv_set(key("gdrive_error"), None)
    _reset()


def connected() -> bool:
    """Whether Drive is connected and ticked for the account in effect. A connection made only for Gmail doesn't
    count."""
    scopes = granted_scopes()
    return (kv_get(key("gdrive_credentials")) is not None and (not scopes or READ_SCOPE in scopes)
            and service_on("drive"))


def linked() -> bool:
    """Whether the account in effect is connected at all, whatever is ticked."""
    return kv_get(key("gdrive_credentials")) is not None


def gmail_granted() -> bool:
    """Whether Harbour may read this account's Gmail: Google allowed it, and it is ticked."""
    return GMAIL_SCOPE in granted_scopes() and service_on("gmail")


def granted_scopes(account: str | None = None) -> set[str]:
    raw = kv_get(key("gdrive_credentials", account))
    scopes = set(json.loads(raw).get("scopes") or []) if raw else set()
    # Changing everything in Drive takes in reading it, whichever boxes were ticked, and so with contacts.
    if DRIVE_SCOPE in scopes:
        scopes |= {READ_SCOPE, FILE_SCOPE}
    return scopes | {CONTACTS_SCOPE} if CONTACTS_WRITE_SCOPE in scopes else scopes


def can_edit(account: str | None = None) -> bool:
    """Whether Harbour may change files in this account's Drive: a connection made before it asked for that can't."""
    return DRIVE_SCOPE in granted_scopes(account) and service_on("drive", account)


def can_backup() -> bool:
    return FILE_SCOPE in granted_scopes(MAIN)


def last_error(account: str | None = None) -> str | None:
    return kv_get(key("gdrive_error", account))


_lock = threading.Lock()
_refreshing: dict = {}
_local = threading.local()
# Each person's Google credentials, refreshed in place as they expire.
_creds: dict[str, object] = {}


def _cache_key() -> str:
    return f"{tenant.key()}|{current()}"


def _reset() -> None:
    with _lock:
        _creds.pop(_cache_key(), None)


def _replaced(creds) -> bool:
    """Whether the person has signed in again since these credentials were read, so Google refusing them says nothing
    about the connection they have now. A sync that was under way, or another Harbour that is still shutting down, can
    hold the old ones. They are dropped here, and the saved ones are read next time."""
    saved = json.loads(kv_get(key("gdrive_credentials")) or "{}").get("refresh_token")
    if creds is None or not saved or saved == creds.refresh_token:
        return False
    with _lock:
        if _creds.get(_cache_key()) is creds:
            del _creds[_cache_key()]
    return True


def works_again() -> bool:
    """Ask Google whether the saved connection of an account marked as refused works after all, and unmark it if so."""
    from google.auth.exceptions import GoogleAuthError
    from google.auth.transport.requests import Request

    try:
        _credentials().refresh(Request())
    except (GoogleAuthError, DriveError, ValueError):
        return False
    kv_set(key("gdrive_error"), None)
    return True


def _credentials():
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    with _lock:
        creds = _creds.get(_cache_key())
        if creds is None:
            raw = kv_get(key("gdrive_credentials"))
            if not raw:
                raise NotConnected("Google Drive is not connected")
            creds = _creds[_cache_key()] = Credentials.from_authorized_user_info(json.loads(raw))
        # Refreshing waits on Google, so it holds a lock of this person's account only.
        refreshing = _refreshing.setdefault(_cache_key(), threading.Lock())
    if not creds.valid:
        with refreshing:
            if not creds.valid:
                try:
                    creds.refresh(Request())
                except RefreshError as e:
                    if not _replaced(creds):
                        raise _refused(e) from e
                    creds = None
    return creds or _credentials()


def _refused(e: Exception) -> DriveError:
    """A failed token refresh. Google being briefly unavailable is retried later; only a refusal (access revoked,
    password changed) asks the person to reconnect, which pauses every sync until they do."""
    if getattr(e, "retryable", False):
        return DriveError(f"Drive API 503: Google sign-in is unavailable: {e}")
    who = email_of()
    kv_set(key("gdrive_error"), "Google refused the saved connection" + (f" for {who}" if who and current() else "")
           + ". Reconnect it in Settings.")
    return NotConnected(str(e))


def session():
    """A per-thread authorised requests session; requests.Session isn't safe to share across threads."""
    from google.auth.transport.requests import AuthorizedSession

    creds = _credentials()
    if getattr(_local, "creds", None) is not creds:
        _local.session = AuthorizedSession(creds)
        _local.creds = creds
    return _local.session


def call(method: str, url: str, **kwargs):
    from google.auth.exceptions import RefreshError

    url = url if url.startswith("http") else API + url
    timeout = kwargs.pop("timeout", 120)
    try:
        resp = session().request(method, url, timeout=timeout, **kwargs)
    except RefreshError as e:
        # A token revoked before it expires gets a 401, and the session's own refresh then fails here.
        if not _replaced(getattr(_local, "creds", None)):
            raise _refused(e) from e
        try:
            resp = session().request(method, url, timeout=timeout, **kwargs)
        except RefreshError as again:
            raise _refused(again) from again
    if resp.status_code >= 400:
        try:
            message = resp.json()["error"]["message"]
        except Exception:
            message = resp.text[:300]
        raise DriveError(f"Drive API {resp.status_code}: {message}")
    return resp


def get_json(path: str, **params) -> dict:
    return call("GET", path, params=params).json()


def send_json(method: str, path: str, body: dict | None = None, **params) -> dict:
    """Change something in Drive. Returns what Drive says it is now, or nothing for a deletion."""
    resp = call(method, path, json=body, params={"supportsAllDrives": "true", **params})
    return resp.json() if resp.content else {}


def paginate(path: str, key: str, **params) -> Iterator[list[dict]]:
    """Yield each page of results; Drive returns at most 1000 per page."""
    token = None
    while True:
        page = get_json(path, **params, **({"pageToken": token} if token else {}))
        yield page.get(key, [])
        token = page.get("nextPageToken")
        if not token:
            return


def _stream(file_id: str, max_bytes: int, write: Callable[[bytes], object]) -> None:
    resp = call("GET", f"/files/{file_id}", params={"alt": "media", "supportsAllDrives": "true"}, stream=True)
    total = 0
    with resp:
        for chunk in resp.iter_content(1024 * 256):
            total += len(chunk)
            if total > max_bytes:
                raise DriveError(f"file is larger than {max_bytes // (1024 * 1024)} MB")
            write(chunk)


def download(file_id: str, max_bytes: int) -> bytes:
    buf = io.BytesIO()
    _stream(file_id, max_bytes, buf.write)
    return buf.getvalue()


def download_to(file_id: str, dest: Path, max_bytes: int) -> None:
    """Write a file's bytes to `dest` as they arrive, so a large file is never held in memory."""
    with open(dest, "wb") as f:
        _stream(file_id, max_bytes, f.write)


def export(file_id: str, mime: str) -> bytes:
    return call("GET", f"/files/{file_id}/export", params={"mimeType": mime}).content


def open_media(file_id: str, range_header: str | None = None):
    """A streaming response for a file's bytes, honouring an HTTP Range so video can seek."""
    headers = {"Range": range_header} if range_header else {}
    return call("GET", f"/files/{file_id}", params={"alt": "media", "supportsAllDrives": "true"},
                headers=headers, stream=True, timeout=60)


def media_source(file_id: str) -> tuple[str, dict[str, str]]:
    """A URL and headers that let a tool outside Python (ffmpeg) read a file's bytes."""
    token = _credentials().token
    url = f"{API}/files/{file_id}?alt=media&supportsAllDrives=true"
    return url, {"Authorization": f"Bearer {token}"}


def create_folder(name: str, parent: str | None, app_properties: dict) -> str:
    body = {"name": name, "mimeType": FOLDER, "appProperties": app_properties, **({"parents": [parent]} if parent else {})}
    return call("POST", "/files", json=body, params={"fields": "id"}).json()["id"]


def upload(name: str, data: bytes | Path, mime: str, parent: str, app_properties: dict) -> str:
    """Uploads bytes, or a file read from disk as it's sent, so a large one needn't be held in memory."""
    meta = {"name": name, "parents": [parent], "appProperties": app_properties}
    size = data.stat().st_size if isinstance(data, Path) else len(data)
    # Starting the upload refreshes the sign-in if it's due, so the file itself goes up with a fresh token and
    # isn't sent a second time half-read.
    start = call(
        "POST", f"{UPLOAD_API}/files", params={"uploadType": "resumable", "fields": "id"}, json=meta,
        headers={"X-Upload-Content-Type": mime, "X-Upload-Content-Length": str(size)},
    )
    headers = {"Content-Type": mime, "Content-Length": str(size)}
    if isinstance(data, Path):
        with open(data, "rb") as f:
            resp = call("PUT", start.headers["Location"], data=f, headers=headers, timeout=600)
    else:
        resp = call("PUT", start.headers["Location"], data=data, headers=headers, timeout=600)
    return resp.json()["id"]


def delete_own(file_id: str) -> None:
    """Delete a file for good, which Drive can't undo. Only ones Harbour made for itself (backups, and the copies
    previews are made from) carry its mark, and nothing else is ever deleted this way: people's files go to the
    trash."""
    try:
        if "recall" not in (get_json(f"/files/{file_id}", fields="appProperties").get("appProperties") or {}):
            raise DriveError("Harbour only deletes files it made for itself")
        call("DELETE", f"/files/{file_id}")
    except DriveError as e:
        if "404" not in str(e):
            raise
