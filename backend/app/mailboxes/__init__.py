"""Every mailbox Harbour reads and acts in, whoever runs it.

An account's id says whose it is: "" for the main Google account, a Google id for another. `current()` is the mailbox
of the account in effect, which `gdrive.using(account)` sets.
"""

from ..importers import gdrive
from . import gmail
from .base import AWAY, PROMOTIONS, Changes, Gone, Listing, Mailbox, MaybeSent, Page, PartlyMoved, State, TooOld, is_gone
from .pace import first

__all__ = ["AWAY", "PROMOTIONS", "Changes", "Gone", "Listing", "Mailbox", "MaybeSent", "Page", "PartlyMoved", "State",
           "TooOld", "accounts", "current", "enabled", "first", "is_gone", "links_to", "of"]


def of(account: str) -> Mailbox:
    return gmail.mailbox


def current() -> Mailbox:
    return of(gdrive.current())


def enabled() -> bool:
    """Whether Harbour reads the mailbox of the account in effect: allowed, and ticked."""
    return gdrive.gmail_granted()


def accounts() -> list[str]:
    """The accounts whose mail Harbour reads."""
    return gdrive.with_service("gmail")


def links_to(link: str | None) -> str | None:
    """The conversation a link made by `Mailbox.link` opens. None for any other address."""
    return gmail.thread_of(link) if link else None
