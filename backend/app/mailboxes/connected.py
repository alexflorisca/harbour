"""Mailboxes that aren't Google's: which are connected, what they sign in with, and the ids Harbour gives their mail.

An account's id begins with its kind, "ms-" for Microsoft and "im-" for one read over IMAP, so it can't be taken for a Google id, which is all digits. Its
settings have the same names as a Google account's, by `gdrive.key`, so everything that reads mail finds them.
"""

import hashlib
import json
import re
import time
from collections.abc import Callable, Iterable
from typing import Literal

from .. import sealed
from ..db import connect, kv_get, kv_set, placeholders, transaction
from ..importers import gdrive
from .base import SignedOut

LIST = "mail_accounts"
# What it signs in with, sealed. Never logged, and left out of the copy in Drive (drive_backup.SECRET_KEYS).
SECRET = "mail_secret"
# Messages the provider wouldn't give, and since when, for the search to ask for again.
WAITING = "mail_waiting_for"
# Everything kept about an account's mail, to forget with it.
SETTINGS = ("gmail_address", "gmail_skip_labels", "gmail_error", "gmail_off", "gmail_sync_started", "mail_history_seen", "mail_arrived_to", "mail_arrived",
            "mail_refresh_started", "mail_refreshed_at", "mail_older_read", "mail_error", "account_label", "gdrive_error",
            "gdrive_asked_again", "mail_invitations", WAITING, "mail_server", SECRET)


def listing() -> list[dict]:
    """The mailboxes connected besides Google's, as {id, kind, email, name}."""
    return json.loads(kv_get(LIST) or "[]")


def ids() -> list[str]:
    return [a["id"] for a in listing()]


def get(account: str) -> dict | None:
    return next((a for a in listing() if a["id"] == account), None)


def account_id(kind: str, whose: str) -> str:
    """The same mailbox always gets the same id, so connecting it again carries on with what is here."""
    return f"{kind}-{hashlib.sha256(whose.encode()).hexdigest()[:20]}"


def add(account: str, kind: str, email: str, name: str, secret: dict) -> None:
    # The secret first: an account in the list without one would be asked for mail it can't reach.
    with gdrive.using(account):
        save_secret(secret)
        kv_set(gdrive.key("gmail_address"), email)
        kv_set(gdrive.key("gdrive_error"), None)
        kv_set(gdrive.key("gmail_error"), None)
        kv_set(gdrive.key("mail_error"), None)
    entry = {"id": account, "kind": kind, "email": email, "name": name}

    def put(known: list[dict]) -> list[dict]:
        return [entry if a["id"] == account else a for a in known] if any(a["id"] == account for a in known) else [*known, entry]

    _change_list(put)


def _change_list(change: Callable[[list[dict]], list[dict]]) -> None:
    """In one go, so that two accounts coming or going at once don't undo each other."""
    with transaction() as c:
        row = c.execute("SELECT value FROM kv WHERE key = ?", (LIST,)).fetchone()
        known = change(json.loads(row["value"]) if row and row["value"] else [])
        c.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (LIST, json.dumps(known)))


def remove(account: str) -> None:
    """Forget an account. What it brought into Harbour is dropped by the caller, first."""
    _change_list(lambda known: [a for a in known if a["id"] != account])
    for name in SETTINGS:
        kv_set(gdrive.key(name, account), None)
    with transaction() as c:
        c.execute("DELETE FROM mail_ids WHERE account = ?", (account,))


def secret() -> dict:
    """What the account in effect signs in with."""
    kept = kv_get(gdrive.key(SECRET))
    try:
        return json.loads(sealed.unseal(kept)) if kept else {}
    except sealed.Unreadable:
        return {}


def save_secret(value: dict) -> None:
    kv_set(gdrive.key(SECRET), sealed.seal(json.dumps(value)))


def signed_out(who: str) -> SignedOut:
    """The provider won't let Harbour in any more. Said in Settings, and nothing more is asked of it until the person
    signs in again."""
    email = (get(gdrive.current()) or {}).get("email") or "this account"
    text = f"{who} signed Harbour out of {email}. Sign in again in Settings."
    kv_set(gdrive.key("gdrive_error"), text)
    return SignedOut(text)


# ---------- ids ----------

Kind = Literal["message", "thread"]


def short(kind: Kind, theirs: str) -> str:
    """Harbour's own id for a message or conversation of the account in effect. A provider's are too long for addresses,
    or change. These begin with a letter that no Gmail id has, and are the same each time."""
    whole = "\0".join((gdrive.current(), kind, theirs))
    return "m" + hashlib.sha256(whole.encode()).hexdigest()[:27]


def remember(pairs: Iterable[tuple[str, str]]) -> None:
    """Keep which of the provider's ids each of these (ours, theirs) stands for."""
    account, pairs = gdrive.current(), dict(pairs)
    known = theirs(pairs)
    # Nearly always there already, and writing holds everything else up.
    if not (fresh := [(ours, its) for ours, its in pairs.items() if ours not in known]):
        return
    with transaction() as c:
        c.executemany("INSERT OR IGNORE INTO mail_ids (id, theirs, account) VALUES (?, ?, ?)",
                      [(ours, its, account) for ours, its in fresh])


OURS = re.compile(r"m[0-9a-f]{27}")


def theirs(ours: Iterable[str]) -> dict[str, str]:
    """The provider's ids for Harbour's, of the account in effect. One that isn't known is left out."""
    wanted, found = list(dict.fromkeys(ours)), {}
    with connect() as c:
        for start in range(0, len(wanted), 500):
            some = wanted[start:start + 500]
            found.update((r["id"], r["theirs"]) for r in c.execute(
                f"SELECT id, theirs FROM mail_ids WHERE account = ? AND id IN ({placeholders(some)})",
                (gdrive.current(), *some)))
    return found


# ---------- asked for again ----------

WAIT_FOR = 2 * 24 * 3600
MOST_WAITING = 500


def waiting() -> dict[str, float]:
    return json.loads(kv_get(gdrive.key(WAITING)) or "{}")


def still_waiting(those: dict[str, float]) -> None:
    kv_set(gdrive.key(WAITING), json.dumps(those) if those else None)


def wait_for(ours: str) -> bool:
    """Ask for a message again at the next sync. False once that has gone on for long enough."""
    those = waiting()
    since = those.setdefault(ours, time.time())
    if time.time() - since > WAIT_FOR or len(those) > MOST_WAITING:
        return False
    still_waiting(those)
    return True


# ---------- links ----------

SIGNED_OUT = re.compile(r"signed Harbour out")
LINK = re.compile(r"/email\?mail=(m[0-9a-f]{27})")


def account_of(ours: str) -> str | None:
    """Which account a message or conversation is in, by Harbour's id for it. None for one of Gmail's."""
    if not OURS.fullmatch(ours):
        return None
    with connect() as c:
        row = c.execute("SELECT account FROM mail_ids WHERE id = ?", (ours,)).fetchone()
    return row["account"] if row else None


def link(thread_id: str) -> str:
    """Where a conversation opens: in Harbour. Without the server's own address, which may change."""
    return f"/email?mail={thread_id}"


def links_to(address: str) -> str | None:
    return m[1] if (m := LINK.fullmatch(address)) else None
