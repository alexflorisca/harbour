"""What every bank Harbour reads looks like to the rest of Money.

Each bank has its own API, sign-in and quirks; a provider hides them behind the same few calls, so syncing,
accounts and the Money page work the same whichever bank it is. Adding a bank is one module here with a `PROVIDER`,
listed in `banks/__init__.py`, plus its connect steps in the frontend's `banks.ts`.

A provider's credentials are one string kept on its connection (`fin_links.session_id`): a token, or JSON for banks
whose tokens are refreshed. A session made from them can say what it now holds through `save`, which the sync keeps
straight away (a refresh token often works only once).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal, Protocol

# A fault on the bank's side says nothing the person can act on, so it reads the same whatever the bank sent.
SERVICE_DOWN = "The bank's service isn't working right now. Harbour will try again later."


class BankError(Exception):
    """Something the bank refused, in words to show.

    `waiting`: the bank hasn't been approved yet (Monzo asks in its app before a new connection can read anything).
    """

    def __init__(self, message: str, status: int = 0, rate_limited: bool = False, waiting: bool = False):
        super().__init__(message)
        self.status = status
        self.rate_limited = rate_limited
        self.waiting = waiting


class Session(Protocol):
    """One connection's view of the bank. Accounts are dicts with uid (what the bank calls it, for the calls
    below), identity (stays the same across reconnects), name, currency, kind (current, savings, credit, loan) and
    tail, and optionally sort_code, account_number and iban. A bank's own savings pots (Starling Spaces, Monzo pots)
    have a uid starting "space:": they're reserved money, and share their account's details."""

    def accounts(self) -> list[dict] | None:
        """The accounts this connection reads, or None when the bank can't list them again after connecting."""

    def balance(self, uid: str) -> int | None:
        """The balance in pence (minor units)."""

    def transactions(self, uid: str, since: date) -> list[dict]:
        """Settled and pending transactions since a day, as rows for `ledger.add_transactions`."""

    def identifiers(self, uid: str) -> dict | None:
        """Sort code, account number and IBAN, when the bank lists them apart from the accounts. None when the
        connection isn't allowed to read them (asked once, not on every sync)."""


@dataclass(frozen=True)
class Provider:
    key: str
    # Shown as the connection's title.
    name: str
    # token: paste a token made at the bank. oauth: send the browser to the bank and back. aggregator: pick a bank
    # from an open banking provider's list.
    connect: Literal["token", "oauth", "aggregator"]
    # How often the bank may be read when nobody is looking.
    every: timedelta
    open: Callable[[str, Callable[[str], None]], Session]
    # Once the first sync is done, how many days back the bank still lets an app read (None: as far as it likes).
    recent_days: int | None = None
    # Ends the bank's access when disconnecting, where the bank offers a way.
    revoke: Callable[[str], None] | None = None
    # For oauth: the bank's sign-in page, from the client details the person made at the bank, the address to come
    # back to and a state; and swapping the code it sends back for the credentials to keep.
    authorize: Callable[[dict, str, str], str] | None = None
    exchange: Callable[[dict, str, str], str] | None = None
    # Its own error says why access ended (a token revoked), rather than consent simply running out.
    says_why: bool = True


def local_day(stamp: str) -> str:
    """The day as it was in the UK, so a card payment at 00:30 lands on the day it was made."""
    try:
        from zoneinfo import ZoneInfo

        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        return moment.astimezone(ZoneInfo("Europe/London")).date().isoformat()
    except (ValueError, KeyError):
        return stamp[:10]


def error_text(res) -> str:
    """The message in a bank's error body, whichever field it uses."""
    try:
        body = res.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        return res.reason_phrase
    return str(body.get("errorMessage") or body.get("message") or body.get("error_description") or body.get("detail")
               or res.reason_phrase)
