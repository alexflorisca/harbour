"""Every mailbox Harbour reads and acts in, whoever runs it.

An account's id says whose it is: "" for the main Google account, a Google id for another, "ms-…" for a Microsoft one and
"im-…" for one read over IMAP (see `connected`). `current()` is the mailbox of the account in effect, which `gdrive.using(account)` sets.
"""

from ..importers import gdrive
from . import connected, gmail, imap, imap_places, imap_server, microsoft, outlook
from .base import (
    AWAY,
    PROMOTIONS,
    Changes,
    Gone,
    Listing,
    Mailbox,
    LOOK_IN_SENT,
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

__all__ = ["AWAY", "LOOK_IN_SENT", "PROMOTIONS", "Changes", "Gone", "Listing", "Mailbox", "MaybeSent", "NotUnderstood", "Page",
           "PartlyMoved", "SignedOut", "State", "TooOld", "account_of", "accounts", "current", "enabled", "first", "is_gone",
           "let_go", "links_to",
           "name_of", "of", "others", "remove", "say", "works_again"]


def of(account: str) -> Mailbox:
    return {microsoft.KIND: outlook.mailbox, imap_server.KIND: imap.mailbox}.get(account.partition("-")[0], gmail.mailbox)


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
    return of(account) is not gmail.mailbox


def works_again() -> bool:
    """Whether an account its provider had refused can be used after all."""
    box = current()
    return (microsoft if box is outlook.mailbox else imap_server if box is imap.mailbox else gdrive).works_again()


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
    others = {a["name"] for a in connected.listing() if a["kind"] == "imap"} | {outlook.mailbox.name}
    return name if name in others else gmail.mailbox.name


def remove() -> None:
    """Forget the connection of the account in effect, which isn't Google's."""
    if current() is imap.mailbox:
        return imap.forget()
    microsoft.forget()
    outlook.forget()


def let_go() -> None:
    """Drop what is kept of the mail of the account in effect, which has been turned off but stays connected."""
    if current() is imap.mailbox:
        imap_server.forget()
        imap_places.forget()


def links_to(link: str | None) -> str | None:
    """The conversation a link made by `Mailbox.link` opens. None for any other address."""
    return (gmail.thread_of(link) or connected.links_to(link)) if link else None
