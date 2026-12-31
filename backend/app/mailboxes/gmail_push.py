"""Hearing from Gmail when an email arrives, instead of asking.

Gmail puts a notice in a Pub/Sub topic of the person's own Google Cloud project, saying which mailbox and nothing about the
email. Harbour fetches notices from a subscription to it by holding a question open, so Google never has to reach
Harbour. That needs a key of its own, for a service account that can read this one subscription, made by
`scripts/instant-email.sh` and pasted in Settings. It is optional: without it, or while it isn't working, mailboxes are
asked every few seconds as before. Notices can be late or lost, so they are asked now and then even when it is.
"""

import base64
import binascii
import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import requests

from .. import tenant
from ..config import get_settings
from ..db import kv_get, kv_set
from ..importers import gdrive

log = logging.getLogger(__name__)

NAME = "harbour-mail"  # what scripts/instant-email.sh calls everything it makes
PUBSUB = "https://pubsub.googleapis.com/v1"
SCOPE = "https://www.googleapis.com/auth/pubsub"
TOKENS = "https://oauth2.googleapis.com/token"
PROJECT = re.compile(r"[a-z][a-z0-9-]{4,61}[a-z0-9]")
# Google answers an empty pull after a minute or so.
PULL_SECONDS = 120
# No answer for this long, empty ones included, and mailboxes are asked again instead.
SILENCE_SECONDS = 240
WAITS = [2, 5, 15, 60]
# A key and its permissions can take a few minutes to work after they are made.
SETTLING_SECONDS = 300
# Gmail stops after 7 days without being asked again, and says to ask daily.
ASK_EVERY = timedelta(days=1)
ASK_AGAIN = timedelta(minutes=5)
ASKED, UNTIL, REFUSED = "gmail_push_asked", "gmail_push_until", "gmail_push_error"
SETTINGS = (ASKED, UNTIL, REFUSED)


class BadKey(ValueError):
    """What was pasted isn't the key. Its message says so in words for the person."""


# ---------- the key ----------


def _file():
    # Beside the Google client: it belongs to the server, not to one person's library.
    return get_settings().data_dir / "gmail-push.json"


def key() -> dict | None:
    try:
        saved = json.loads(_file().read_text())
        return saved if saved["project_id"] and saved["private_key"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def read_key(pasted: str) -> dict:
    """The key in what was pasted: as the script prints it, or as Google's own file."""
    text = pasted.strip()
    if not text.startswith("{"):
        try:
            # Copied from a terminal, it may be broken into lines.
            text = base64.b64decode("".join(text.split()).strip("-"), validate=True).decode()
        except (binascii.Error, UnicodeDecodeError):
            raise BadKey("That isn’t the whole key. Copy everything between the two lines the command printed.") from None
    try:
        found = json.loads(text)
        if found["type"] != "service_account" or not PROJECT.fullmatch(found["project_id"]):
            raise KeyError
        kept = {k: str(found[k]) for k in ("type", "project_id", "private_key_id", "private_key", "client_email")}
        # Where the key is shown to is Google's address, whatever was pasted.
        kept["token_uri"] = TOKENS
        _session(kept)
    except (ValueError, KeyError, TypeError):
        raise BadKey("That isn’t the whole key. Copy everything between the two lines the command printed.") from None
    return kept


def project_number() -> str | None:
    """The Google Cloud project Harbour signs in through, which the topic has to be in."""
    number = (gdrive.client() or ("", ""))[0].partition("-")[0]
    return number if number.isdigit() else None


def save(found: dict) -> None:
    path = _file()
    fresh = path.with_suffix(".new")
    fresh.unlink(missing_ok=True)
    # Only this computer's user may read it, from the moment it exists.
    with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(found, f)
    fresh.replace(path)
    listener.start()


def forget() -> None:
    _file().unlink(missing_ok=True)
    listener.stop()


def _session(k: dict) -> requests.Session:
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2.service_account import Credentials

    return AuthorizedSession(Credentials.from_service_account_info(k, scopes=[SCOPE]))


# ---------- asking Gmail for notices ----------


def _due() -> bool:
    asked = kv_get(gdrive.key(ASKED))
    if not asked:
        return True
    return datetime.fromisoformat(asked) < datetime.now(UTC) - (ASK_AGAIN if kv_get(gdrive.key(REFUSED)) else ASK_EVERY)


def keep_asking(again: bool = False) -> None:
    """Have Gmail send notices about the account in effect, which it does for a week at a time."""
    k = key()
    if not k or not (again or _due()):
        return
    kv_set(gdrive.key(ASKED), datetime.now(UTC).isoformat())
    from .gmail import watch

    try:
        until = watch(f"projects/{k['project_id']}/topics/{NAME}")
    except (gdrive.DriveError, requests.RequestException) as e:
        # What Gmail promised before still stands. Asked again in a few minutes.
        log.warning("gmail: it won't send notices of new mail: %s", e)
        kv_set(gdrive.key(REFUSED), str(e)[:300])
        if again or not _promised():
            kv_set(gdrive.key(UNTIL), None)
        return
    kv_set(gdrive.key(UNTIL), until.isoformat())
    kv_set(gdrive.key(REFUSED), None)


def stop_asking() -> None:
    """Have Gmail stop, for the account in effect."""
    from .gmail import unwatch

    if kv_get(gdrive.key(UNTIL)):
        try:
            unwatch()
        except (gdrive.DriveError, requests.RequestException):
            log.info("gmail: couldn't stop its notices; they end by themselves within a week")
    for name in SETTINGS:
        kv_set(gdrive.key(name), None)


def _promised() -> bool:
    until = kv_get(gdrive.key(UNTIL))
    return bool(until) and datetime.fromisoformat(until) > datetime.now(UTC)


def working() -> bool:
    """Whether Gmail tells Harbour about the account in effect."""
    return listener.hearing() and _promised()


# ---------- listening ----------


class Listener:
    """Waits for notices, for every library on this server, and passes each on to whoever's mailbox it is about."""

    def __init__(self) -> None:
        self.on_notice: Callable[[str], None] = lambda address: None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._heard_at: float | None = None
        self._since = 0.0
        self._error = ""

    def start(self) -> None:
        """Start listening, or start again with the key as it is now."""
        with self._lock:
            self._stop.set()
            self._heard_at, self._error, self._since = None, "", time.monotonic()
            if not (k := key()):
                return
            # The one before may be in the middle of a pull. It has its own event, and says no more once that is set.
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._listen, args=(k, self._stop), name="harbour-gmail-push", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._stop.set()
            self._heard_at, self._error = None, ""

    def hearing(self) -> bool:
        return self._heard_at is not None and time.monotonic() - self._heard_at < SILENCE_SECONDS

    def error(self) -> str:
        """Why nothing is heard, once a new key has had time to start working."""
        return self._error if self.settled() and not self.hearing() else ""

    def settled(self) -> bool:
        return time.monotonic() - self._since > SETTLING_SECONDS

    def _listen(self, k: dict, stop: threading.Event) -> None:
        session, failed = _session(k), 0
        where = f"{PUBSUB}/projects/{k['project_id']}/subscriptions/{NAME}"
        while not stop.is_set():
            began = time.monotonic()
            try:
                addresses = self._pull(session, where)
            except Exception as e:  # noqa: BLE001 - whatever it is, it's tried again, and mailboxes are asked meanwhile
                if stop.is_set():
                    return
                log.log(logging.WARNING if failed == 3 else logging.DEBUG, "gmail: can't fetch its notices: %s", e)
                self._error, failed = str(e)[:300], failed + 1
                stop.wait(WAITS[min(failed, len(WAITS)) - 1])
                continue
            if stop.is_set():
                return
            self._heard_at, self._error, failed = time.monotonic(), "", 0
            for address in addresses:
                try:
                    self.on_notice(address)
                except Exception:
                    log.exception("couldn't act on a notice of new mail")
            if not addresses:
                # In case Google ever answers an empty pull at once.
                stop.wait(max(0.0, 1 - (time.monotonic() - began)))

    @staticmethod
    def _pull(session: requests.Session, where: str) -> list[str]:
        """The addresses that notices have come for, waiting for one if there are none."""
        try:
            reply = session.post(f"{where}:pull", json={"maxMessages": 100}, timeout=(10, PULL_SECONDS))
        except requests.ReadTimeout:
            return []
        if reply.status_code == 504:
            return []  # how Google may say that none came
        if reply.status_code != 200:
            raise RuntimeError(f"Pub/Sub {reply.status_code}: {_why(reply)}")
        received = reply.json().get("receivedMessages") or []
        if received:
            # Said before acting on them: one that is lost is made up for by asking now and then.
            session.post(f"{where}:acknowledge", json={"ackIds": [r["ackId"] for r in received]}, timeout=30)
        return list(dict.fromkeys(a for r in received if (a := _address(r.get("message") or {}))))


def _why(reply: requests.Response) -> str:
    try:
        return reply.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return reply.text[:200]


def _address(message: dict) -> str | None:
    try:
        return str(json.loads(base64.urlsafe_b64decode(message["data"]))["emailAddress"]).lower()
    except (ValueError, KeyError, TypeError):
        return None


listener = Listener()


def status() -> dict:
    """For Settings: whether it is set up, whether it works for each Gmail account of this library, and why not."""
    problems, waiting = [listener.error()], False
    for account in gdrive.with_service("gmail"):
        with gdrive.using(account):
            if not working():
                waiting = True
                problems.append(kv_get(gdrive.key(REFUSED)) if listener.settled() else "")
    on = key() is not None
    return {"on": on, "working": on and not waiting, "error": next(filter(None, problems), "") if on else "",
            "project": project_number(), "can_set_up": tenant.is_owner()}
