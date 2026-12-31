"""What Harbour asks of a mailbox, whoever runs it.

A message is a dict in one shape for every provider, which began as Gmail's and is now Harbour's own:

    {"id", "threadId", "labelIds": [...], "internalDate": milliseconds, "snippet", "payload": a part}
    a part: {"partId", "mimeType", "filename", "headers": [{"name", "value"}], "body": {...}, "parts": [...]}
    a body: {"size", and "data" (base64url) or "attachmentId" (fetched on its own when needed)}

`labelIds` says where the message is and how it's marked, with INBOX, UNREAD, STARRED, SENT, DRAFT, SPAM, TRASH and
CATEGORY_PROMOTIONS meaning the same everywhere.
"""

import re
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Literal

from ..importers import gdrive
from ..receipt_text import SELLING

# A mailing that is selling something.
PROMOTIONS = "CATEGORY_PROMOTIONS"
AWAY = {"TRASH", "SPAM"}

Place = Literal["all", "starred", "sent", "spam", "trash"]


class Gone(gdrive.DriveError):
    """The message or conversation isn't there any more."""


class SignedOut(gdrive.NotConnected):
    """The provider won't let Harbour in until the person signs in again. Its message says so in words for them."""


class NotUnderstood(gdrive.DriveError):
    """A search asks for something this mailbox can't look for. Its message says what."""


class TooOld(Exception):
    """The mailbox no longer knows what changed since a marker: read it all again."""


# Not every provider puts what it was handed in Sent by itself, so its not being there doesn't say it hasn't gone.
LOOK_IN_SENT = "Look in Sent, and if it isn't there, ask whoever it's for before sending it again."


class MaybeSent(Exception):
    """The connection was lost once an email had been handed over, so it may have gone. Never send it again."""


class PartlyMoved(Exception):
    """A move stopped part way. `was` is what had moved, as `Mailbox.move` returns it."""

    def __init__(self, was: dict[str, str], why: Exception) -> None:
        super().__init__(str(why))
        self.was, self.why = was, why


def readable(text: str | None) -> str:
    """Text that can be stored and sent on, without halves of characters or the like, which a sender can put in an email."""
    return (text or "").encode("utf-8", "replace").decode().replace("\0", "")


def is_selling(subject: str, bulk: bool) -> bool:
    """Whether an email is a promotion, for a mailbox that doesn't say: a mailing whose subject sells something."""
    return bulk and bool(SELLING.search(subject))


def is_gone(e: Exception) -> bool:
    return isinstance(e, Gone) or bool(re.search(r"\bAPI 404\b", str(e)))


@dataclass
class State:
    """How a mailbox stands."""

    address: str
    marker: str
    """Changes whenever something happens in the mailbox."""
    total: int | None = None
    """Every message in it, for showing how far the first read has got."""


Ref = dict[str, str]
"""A message by its {id, threadId}."""


@dataclass
class Listing:
    """What is in the inbox, without reading any of it. Each list is newest first."""

    inbox: list[Ref]
    unread: set[str]
    starred: set[str]
    attached: set[str]
    past: list[Ref]
    """Inbox mail from before the window."""
    sent: list[Ref]
    """What the person sent within it."""


@dataclass
class Page:
    """Some of the mail worth finding in a search."""

    ids: list[str]
    read: bool = True
    """False for mail that isn't worth reading, but is kept if it has been."""
    marker: str | None = None
    """On the last page: what to ask `changes` for next."""


@dataclass
class Changes:
    wanted: dict[str, bool] = field(default_factory=dict)
    """Messages to read (True) or to drop (False), by id."""
    marker: str = ""


class Mailbox(ABC):
    """The mailbox of the account in effect (see `gdrive.using`). Trouble is raised as a `gdrive.DriveError`."""

    name: str
    """What people call it: "Gmail"."""
    folders = False
    """Whether an email sits in one folder, rather than having any number of labels."""

    @abstractmethod
    def can_act(self) -> bool:
        """Whether Harbour may archive, mark and send, and not just read."""

    @abstractmethod
    def state(self) -> State:
        """How the mailbox stands. Asked every few seconds, so it is one small request."""

    def tells(self) -> bool:
        """Whether the mailbox lets Harbour know by itself when something happens in it, so it needn't be asked so often."""
        return False

    def arrived(self, since: str) -> list[Ref]:
        """What came into the inbox since a marker `state` gave, newest first, to show before the whole inbox is listed
        again. It may name mail that was there before. A mailbox that can't tell in one small request names none."""
        return []

    # ---------- reading ----------

    @abstractmethod
    def message(self, message_id: str, headers: list[str] | None = None) -> dict | None:
        """One message in full, or with only these headers and no text. None when it's gone."""

    @abstractmethod
    def messages(self, ids: list[str], headers: list[str] | None = None) -> Iterable[dict]:
        """Several messages, as `message` gives them, without any that have gone."""

    @abstractmethod
    def conversation(self, thread_id: str, headers: list[str] | None = None, marks: bool = False) -> list[dict]:
        """A conversation's messages, oldest first: in full, with only these `headers`, or only their labels (`marks`).
        Raises Gone."""

    @abstractmethod
    def attachment(self, message_id: str, body: dict) -> bytes:
        """The file in a part's `body`."""

    @abstractmethod
    def holds(self, thread_id: str) -> bool:
        """Whether the conversation is in this mailbox."""

    # ---------- the inbox ----------

    @abstractmethod
    def listing(self, days: int, limit: int, older: int, kept: set[str]) -> Listing:
        """The inbox's last `days`, at most `limit` messages, and up to `older` from before then, of which those in the
        `kept` conversations are listed with the recent ones."""

    @abstractmethod
    def older_read_count(self, days: int) -> int:
        """About how much read, unstarred mail has been in the inbox for more than `days`."""

    @abstractmethod
    def older_read(self, days: int) -> list[Ref]:
        """That mail."""

    # ---------- finding ----------

    @abstractmethod
    def find(self, q: str, place: Place, label: str | None, after: str | None, size: int) -> tuple[list[str], str | None]:
        """A page of conversations matching what someone typed, newest first, and where the next page starts."""

    @abstractmethod
    def labels(self) -> list[dict]:
        """The person's own labels or folders, as {id, name}."""

    # ---------- changing ----------

    @abstractmethod
    def mark(self, ids: list[str], read: bool | None = None, starred: bool | None = None) -> None: ...

    @abstractmethod
    def move(self, ids: list[str], to: Literal["archive", "trash", "spam"]) -> dict[str, str]:
        """Take messages out of the inbox, to the archive, the trash or spam. Returns what `put_back` needs to know,
        by message id. Raises PartlyMoved when it stops part way."""

    @abstractmethod
    def put_back(self, moved: list[str], away: str | None, inbox: list[str], was: dict[str, str]) -> set[str] | None:
        """Undo a move: `moved` went to `away` ("trash", "spam" or, from `label`, a folder), `inbox` are those that had been
        in the inbox, and `was` is what `move` or `label` returned. One that `was` "" goes to the inbox.
        Returns those that are back, where some may have been left alone because they had been moved again since. Raises
        PartlyMoved when it stops part way, whose `was` has those that are back."""

    @abstractmethod
    def to_inbox(self, messages: list[dict]) -> list[str]:
        """Put a conversation's messages in the inbox, from wherever they are. The person's own go back to Sent. Returns
        the ids of those now in the inbox."""

    @abstractmethod
    def label(self, ids: list[str], add: list[str], remove: list[str]) -> dict[str, str]:
        """Change labels. With folders, move to the one in `add`, and return what `put_back` needs to know of each message
        that moved. Raises PartlyMoved when that stops part way."""

    @abstractmethod
    def send(self, message: EmailMessage, thread_id: str | None = None, answering: str | None = None,
             small: bool = False) -> dict:
        """Send an email, in a conversation if one is given, answering that message. `small` says it has no files.
        Returns {id, threadId}. Raises MaybeSent if it can't be known whether it went. Never tries twice once it may
        have gone."""

    # ---------- the search index ----------

    @abstractmethod
    def scan(self, state: State, left_out: set[str]) -> Iterator[Page]:
        """All the mail worth finding in a search, without spam, trash, drafts and what is under the labels left out."""

    @abstractmethod
    def changes(self, since: str, left_out: set[str]) -> Changes:
        """What has changed since a marker. Raises TooOld when only `scan` can tell."""

    def never_read(self, left_out: set[str]) -> Iterator[Page]:
        """Mail that `scan` covers now but didn't when this mailbox was first read."""
        return iter(())

    @abstractmethod
    def ids_in(self, label_id: str) -> set[str]:
        """Every message under a label or in a folder."""

    # ---------- the rest ----------

    @abstractmethod
    def link(self, thread_id: str, address: str) -> str:
        """Where a conversation opens."""

    @abstractmethod
    def explain(self, message: str) -> dict:
        """A failure in words the page can show, with what to do about it: {text, link, reconnect}."""
