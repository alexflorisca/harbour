"""What modules can do when asked: "journal: a good day", "I watered the fern", "schedule lunch on Friday at 1".

A module declares `Spoken`, and voice.py offers it each request in what was said, before the local model sees it. What it
does for a request typed in plain words, which the AI reads (typed.py), is each a `Typed`. Here too are the parts of
speech several modules read: a time, and which of their things was named."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Spoken:
    kind: str
    """What a saved action is, such as "journal"."""
    label: str
    """What it is called on screen when it is checked before saving, such as "Journal"."""
    read: Callable[[str], list[dict]]
    """Given one request, the actions it plainly asks this module for, each with "text", an optional "detail" to show
    beside it, and anything `save` needs. Empty when the request isn't for this module."""
    save: Callable[[dict], None]
    """Saves an action once the person has checked it, and perhaps changed its "text"."""
    starts: str = ""
    """How a request to this module begins, as a pattern, where that can't be mistaken for part of something else being
    said. It lets one start partway through: "call mum and add a journal entry …"."""
    dictated: bool = False
    """The words are kept as they are said. Sentences that follow join the same action until something else is asked
    for, and the person can choose this instead of a task or a note."""
    names_people: bool = False
    """Its text is written by the person and may call people by first name, which is then written in full."""
    private: str = ""
    """What a request to this module mentions, as a pattern, where its words must never reach an AI."""


@dataclass(frozen=True)
class Typed:
    """Something that can be asked for in plain words, for the AI to pick out."""
    kind: str
    """What a saved action is. One that `Spoken` has too is the same thing."""
    label: str
    """What it is called on screen when it is checked before saving."""
    what: str
    """What the AI is told it is for, and which of the fields in `typed.FIELDS` it fills in."""
    read: Callable[[dict], dict | None]
    """Given the fields the AI filled in, the action: "text", an optional "detail" to show beside it, and anything `save`
    needs. None when they don't make one, and the request is then kept as a task. Nothing in them can be relied on."""
    save: Callable[[dict], str | None]
    """Saves an action once the person has checked it. An address it returns is where to carry on, and is opened."""
    names: Callable[[], list[str]] | None = None
    """What it can be done to, by name, for the AI to choose from: the habits, say."""
    offered: Callable[[], bool] = lambda: True
    """Whether it can be done just now, such as only with a calendar connected."""
    names_people: bool = False
    """As in `Spoken`."""


def as_day(value) -> str | None:
    """A day an AI gave, or None if it isn't one."""
    try:
        return date.fromisoformat(str(value)).isoformat() if value else None
    except ValueError:
        return None


def as_time(value) -> str | None:
    """A time of day an AI gave as HH:MM, or None if it isn't one."""
    return value if isinstance(value, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value) else None


_HOURS = {w: n for n, w in enumerate(
    ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"), 1)}
_WORD = "|".join(_HOURS)
_HALF = r"([ap])\.?m\b\.?"
_CLOCK = rf"(\d{{1,2}}|{_WORD})(?:[:.](\d{{2}}))?(?:\s*{_HALF}|\s*o'?clock)?"
_RANGE = re.compile(rf"\b(?:at|from)\s+{_CLOCK}(?:\s*(?:to|until|till|-|–)\s*{_CLOCK})?(?![\w:])", re.IGNORECASE)
_BARE = re.compile(rf"\b(\d{{1,2}})(?:[:.](\d{{2}}))?\s*{_HALF}", re.IGNORECASE)
_PAST = re.compile(rf"\b(?:at\s+)?(half|quarter)\s+(past|to)\s+(\d{{1,2}}|{_WORD})(?:\s*{_HALF})?(?!\w)", re.IGNORECASE)
_NOON = re.compile(r"\bat\s+(?:noon|midday)\b", re.IGNORECASE)
_LENGTH = re.compile(
    rf"\bfor\s+(?:(half an hour)|(an hour and a half)|(an hour)|(\d{{1,3}}|{_WORD})\s*(hours?|minutes?|mins?))(?!\w)", re.IGNORECASE)


def _minutes(hour: str, minute: str | None, half: str | None, morning: bool) -> int | None:
    """Minutes into the day. With no am or pm, 1 to 7 is the afternoon unless the morning was mentioned."""
    h = _HOURS.get(hour.lower()) or int(hour)
    m = int(minute or 0)
    if h > 23 or m > 59 or (half and not 1 <= h <= 12):
        return None
    if half:
        h = h % 12 + (12 if half.lower() == "p" else 0)
    elif 1 <= h <= 7 and not morning:
        h += 12
    return h * 60 + m


def time_in(text: str) -> tuple[str | None, int | None, str]:
    """The time of day in what was said as "HH:MM", how many minutes it goes on for, and the words left over."""
    morning = re.search(r"\bmorning\b", text, re.IGNORECASE) is not None
    length = None
    if m := _LENGTH.search(text):
        if m[4]:
            length = (_HOURS.get(m[4].lower()) or int(m[4])) * (60 if m[5].lower().startswith("h") else 1)
        else:
            length = 30 if m[1] else 90 if m[2] else 60
        text = text[:m.start()] + text[m.end():]
    start = None
    if m := _PAST.search(text):
        start = _minutes(m[3], None, m[4], morning)
        if start is not None:
            start += (30 if m[1].lower() == "half" else 15) * (1 if m[2].lower() == "past" else -1)
    elif m := _NOON.search(text):
        start = 12 * 60
    elif m := _RANGE.search(text):
        start = _minutes(m[1], m[2], m[3] or m[6], morning)
        end = _minutes(m[4], m[5], m[6], morning) if m[4] else None
        if start is not None and end is not None and end > start:
            length = end - start
    elif m := _BARE.search(text):
        start = _minutes(m[1], m[2], m[3], morning)
    if start is None or m is None:
        return None, length, text
    return f"{start // 60 % 24:02d}:{start % 60:02d}", length, text[:m.start()] + text[m.end():]


def day_and_time(day: str, at: str | None = None) -> str:
    """A day, and perhaps a time, as people say it: "Tomorrow, 15:00"."""
    d, today = date.fromisoformat(day), date.today()
    if d == today:
        name = "Today"
    elif d == today + timedelta(days=1):
        name = "Tomorrow"
    elif d == today - timedelta(days=1):
        name = "Yesterday"
    elif today < d < today + timedelta(days=7):
        name = d.strftime("%A")
    else:
        name = f"{d.day} {d.strftime('%b')}" + (f" {d.year}" if d.year != today.year else "")
    return f"{name}, {at}" if at else name


_SMALL = {"a", "an", "the", "my", "our", "some", "and", "of", "for", "to", "with", "in", "on"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[^\W_]+", text.casefold()) if w not in _SMALL}


def named[T](said: str, things: list[tuple[str, T]]) -> T | None:
    """Which of these things was meant, by name: the only one whose name has every word that was said, or whose every
    word was said. None when it could be several, or none."""
    words = _words(said)
    if not words:
        return None
    exact = [thing for name, thing in things if _words(name) == words]
    if len(exact) == 1:
        return exact[0]
    near = [thing for name, thing in things if (theirs := _words(name)) and (words <= theirs or theirs <= words)]
    return near[0] if len(near) == 1 else None
