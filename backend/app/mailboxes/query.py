"""What someone typed into the email search, taken apart for the mailboxes that don't speak Gmail's search language.

The usual words of that language work: from:, to:, subject:, has:attachment, is:unread, is:read, is:starred, before:,
after:, older_than: and newer_than:. One that a mailbox can't look for is said so, never passed over, or the results would
be wrong without a hint of it.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from .base import NotUnderstood

TERM = re.compile(r'(-?)(?:([A-Za-z_]+):)?(?:"([^"]*)"|\(([^()]*)\)|(\S+))')
AGE = re.compile(r"(\d{1,4})([dmy])", re.IGNORECASE)
EITHER = re.compile(r"\b(?:OR|AND)\b|[{}|]")
DAYS = {"d": 1, "m": 30, "y": 365}
# The rest of Gmail's words, which would otherwise be looked for as they are and quietly find nothing.
GMAILS = {"in", "is", "has", "label", "category", "cc", "bcc", "filename", "list", "larger", "smaller", "size", "deliveredto",
          "rfc822msgid", "around", "after", "before", "older", "newer", "older_than", "newer_than"}
SAID_OF = {"from": "sender", "to": "to", "subject": "subject"}


@dataclass
class Query:
    words: list[str] = field(default_factory=list)
    """Anywhere in the email. One with spaces is to be found as it is."""
    sender: list[str] = field(default_factory=list)
    to: list[str] = field(default_factory=list)
    subject: list[str] = field(default_factory=list)
    files: bool = False
    read: bool | None = None
    starred: bool | None = None
    after: datetime | None = None
    before: datetime | None = None

    @property
    def text(self) -> bool:
        """Whether there are words to look for, and not only marks and days."""
        return bool(self.words or self.sender or self.to or self.subject)


def _day(value: str) -> datetime | None:
    m = re.fullmatch(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", value)
    try:
        return datetime.combine(date(*map(int, m.groups())), datetime.min.time(), UTC) if m else None
    except ValueError:
        return None


def _ago(value: str) -> datetime | None:
    m = AGE.fullmatch(value)
    try:
        return datetime.now(UTC) - timedelta(days=int(m[1]) * DAYS[m[2].lower()]) if m else None
    except OverflowError:
        return None


def read(typed: str, name: str, me: str = "") -> Query:
    """`name` is what the mailbox is called, for saying what it can't do, and `me` its address."""
    q = Query()
    for minus, key, quoted, group, plain in TERM.findall(typed):
        key, value = key.lower(), (quoted or group or plain).strip()
        whole = f"{minus}{key + ':' if key else ''}{value}"
        if not value:
            continue
        if minus or (group and (not key or EITHER.search(group))) or plain in ("OR", "AND", "|") or plain[:1] == "{":
            raise NotUnderstood(f"{name} can’t search with “{whole}”. Leave it out and search again.")
        if not key:
            q.words.append(value)
        elif key in SAID_OF:
            getattr(q, SAID_OF[key]).append(me if me and key != "subject" and value.lower() == "me" else value)
        elif (key, value.lower()) == ("has", "attachment"):
            q.files = True
        elif key == "is" and value.lower() in ("read", "unread"):
            q.read = value.lower() == "read"
        elif key == "is" and value.lower() in ("starred", "flagged"):
            q.starred = True
        elif key in ("after", "newer") and (day := _day(value)):
            q.after = day
        elif key in ("before", "older") and (day := _day(value)):
            q.before = day
        elif key == "newer_than" and (day := _ago(value)):
            q.after = day
        elif key == "older_than" and (day := _ago(value)):
            q.before = day
        elif key in GMAILS:
            raise NotUnderstood(f"{name} can’t search with “{whole}”. Leave it out and search again.")
        else:
            q.words.append(whole)
    return q
