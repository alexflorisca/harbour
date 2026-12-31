"""Every mailbox Harbour reads and acts in, whoever runs it.

An account's id says whose it is: "" for the main Google account, a Google id for another, and "ms-…" for a Microsoft one
(see `connected`). `current()` is the mailbox of the account in effect, which `gdrive.using(account)` sets.
"""

from ..importers import gdrive
from . import connected, gmail, microsoft, outlook
from .base import (
    AWAY,
    PROMOTIONS,
    Changes,
    Gone,
    Listing,
    Mailbox,
    MaybeSent,
    NotUnderstood,
    Page,
    PartlyMoved,
    SignedOut,
    State,
    TooOld,
    is_gone,
)
from .pace import first

__all__ = ["AWAY", "PROMOTIONS", "Changes", "Gone", "Listing", "Mailbox", "MaybeSent", "NotUnderstood", "Page",
           "PartlyMoved", "SignedOut", "State", "TooOld", "account_of", "accounts", "current", "enabled", "first", "is_gone", "links_to",
           "name_of", "of", "others", "remove", "say", "works_again"]


def of(account: str) -> Mailbox:
    return outlook.mailbox if account.startswith(f"{microsoft.KIND}-") else gmail.mailbox


def current() -> Mailbox:
    return of(gdrive.current())


def others() -> list[str]:
    """The connected accounts that aren't Google's, ticked or not."""
    return connected.ids()


def enabled() -> bool:
    """Whether Harbour reads the mailbox of the account in effect: allowed, and ticked."""
    account = gdrive.current()
    return gdrive.service_on("gmail") and account in connected.ids() if _is_other(account) else gdrive.gmail_granted()


def account_of(ours: str) -> str | None:
    """The account a message or conversation is in, when its id alone says so."""
    return connected.account_of(ours)


def accounts() -> list[str]:
    """The accounts whose mail Harbour reads."""
    return gdrive.with_service("gmail") + [a for a in connected.ids() if gdrive.service_on("gmail", a)]


def _is_other(account: str) -> bool:
    return account.startswith(f"{microsoft.KIND}-")


def works_again() -> bool:
    """Whether an account its provider had refused can be used after all."""
    return microsoft.works_again() if _is_other(gdrive.current()) else gdrive.works_again()


def say(e: Exception) -> str:
    """A refusal in words for the person, naming whoever refused."""
    text = str(e)
    if isinstance(e, (SignedOut, NotUnderstood)):
        return text
    if text.startswith("Drive API"):
        return gdrive.plain(text).replace("Drive", "Gmail")
    return gdrive.plain(text)


def name_of(e: Exception) -> str:
    """Which mailbox a failure is about."""
    name = str(e).partition(" API ")[0]
    return name if name in (outlook.mailbox.name,) else gmail.mailbox.name


def remove() -> None:
    """Forget the connection of the account in effect, which isn't Google's."""
    microsoft.forget()
    outlook.forget()


def links_to(link: str | None) -> str | None:
    """The conversation a link made by `Mailbox.link` opens. None for any other address."""
    return (gmail.thread_of(link) or connected.links_to(link)) if link else None
