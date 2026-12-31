"""Understanding a search: filter operators like tag: and dates said in words."""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

KIND_ALIASES = {
    "note": "note", "notes": "note",
    "document": "document", "documents": "document", "doc": "document", "docs": "document", "file": "document",
    "scan": "document", "pdf": "document", "image": "document", "photo": "document",
    "audio": "audio", "memo": "audio", "voice": "audio", "recording": "audio",
}
MIME_ALIASES = {"pdf": "application/pdf", "image": "image/", "photo": "image/"}
TODO_STATES = {"true": "done", "false": "open", "*": "any"}
HAS_ALIASES = {"attachment": "attachment", "file": "attachment", "reminder": "reminder", "task": "task", "link": "link"}
OPERATOR_RE = re.compile(
    r'(?<!\S)(-?)(tag|in|notebook|type|kind|is|before|after|from|source|intitle|title|todo|created|updated|has)'
    r':("[^"]*"|\S+)|(?<!\S)#([\w\-]+)|(?<!\S)(any):(?=\s|$)',
    re.IGNORECASE,
)
# Dates said in words inside an ordinary search ("pdfs from last month"). Each becomes a filter on when items
# were added, and is reported back so the app can show it and offer to remove it.
SPOKEN_DATES = [
    (re.compile(r"\b(?:from |in |during )?(?:the )?(?:past|last) (\d{1,3}) days?\b", re.I), "days"),
    (re.compile(r"\b(?:from |in |during )?(?:the )?(?:past|last) week\b", re.I), "week"),
    (re.compile(r"\b(?:from |in |during )?(?:the )?(?:past|last) month\b", re.I), "month"),
    (re.compile(r"\b(?:from |in |during )?(?:the )?(?:past|last) year\b", re.I), "year"),
    (re.compile(r"\b(?:from |in )?this week\b", re.I), "this_week"),
    (re.compile(r"\b(?:from |in )?this month\b", re.I), "this_month"),
    (re.compile(r"\b(?:from |on )?yesterday\b", re.I), "yesterday"),
    (re.compile(r"\b(?:from )?today\b", re.I), "today"),
]


@dataclass
class ParsedQuery:
    text: str
    tag: str | None = None
    notebook: str | None = None
    kind: str | None = None
    mime: str | None = None
    pinned: bool | None = None
    before: str | None = None
    after: str | None = None
    source: str | None = None
    exclude_tags: list[str] = field(default_factory=list)
    title_words: list[str] = field(default_factory=list)
    any_terms: bool = False
    todo: str | None = None  # "open", "done" or "any"
    updated_after: str | None = None
    tagged: bool | None = None
    has: list[str] = field(default_factory=list)
    # Dates understood from words, as (label, the query without those words).
    understood: list[tuple[str, str]] = field(default_factory=list)

    @property
    def has_filters(self) -> bool:
        return any((self.tag, self.notebook, self.kind, self.mime, self.pinned, self.before, self.after, self.source,
                    self.exclude_tags, self.title_words, self.todo, self.updated_after, self.tagged is not None,
                    self.has))


def _date_bound(value: str, end: bool) -> str | None:
    """'2024', '2024-03' or '2024-03-15' as an ISO bound; end=True gives the first moment after the period."""
    m = re.fullmatch(r"(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", value)
    if not m:
        return None
    y, mo, d = int(m[1]), int(m[2] or 1), int(m[3] or 1)
    try:
        day = date(y, mo, d)
    except ValueError:
        return None
    if end:
        if m[3]:
            return (day + timedelta(days=1)).isoformat()
        if m[2]:
            return f"{y + (mo == 12):04d}-{mo % 12 + 1:02d}-01"
        return f"{y + 1:04d}-01-01"
    return f"{y:04d}-{mo:02d}-{d:02d}"


def _relative(value: str, today: date | None = None) -> str | None:
    """Evernote-style relative dates: day, week, month, year, optionally minus a count (day-7, month-2), as the
    start of that period. Also today, yesterday and absolute dates (2024, 2024-03, 2024-03-15)."""
    today = today or date.today()
    v = value.lower()
    if v in ("today", "day"):
        return today.isoformat()
    if v == "yesterday":
        return (today - timedelta(days=1)).isoformat()
    m = re.fullmatch(r"(day|week|month|year)(?:-(\d{1,4}))?", v)
    if not m:
        return _date_bound(value, end=False)
    n = int(m[2] or 0)
    if m[1] == "day":
        return (today - timedelta(days=n)).isoformat()
    if m[1] == "week":
        return (today - timedelta(days=today.weekday() + 7 * n)).isoformat()
    if m[1] == "month":
        months = today.year * 12 + today.month - 1 - n
        return f"{months // 12:04d}-{months % 12 + 1:02d}-01"
    return f"{today.year - n:04d}-01-01"


def _spoken_date(kind: str, m: re.Match, today: date) -> tuple[str, str | None, str]:
    """(after, before, label) for a date said in words."""
    if kind == "days":
        n = int(m[1])
        return (today - timedelta(days=n)).isoformat(), None, f"Added in the last {n} days"
    if kind == "week":
        return (today - timedelta(days=7)).isoformat(), None, "Added in the last week"
    if kind == "month":
        return (today - timedelta(days=31)).isoformat(), None, "Added in the last month"
    if kind == "year":
        return (today - timedelta(days=365)).isoformat(), None, "Added in the last year"
    if kind == "this_week":
        return (today - timedelta(days=today.weekday())).isoformat(), None, "Added this week"
    if kind == "this_month":
        return today.replace(day=1).isoformat(), None, "Added this month"
    if kind == "yesterday":
        return (today - timedelta(days=1)).isoformat(), today.isoformat(), "Added yesterday"
    return today.isoformat(), None, "Added today"


def parse(q: str, today: date | None = None) -> ParsedQuery:
    """Pull filter operators (tag:, in:, type:, is:pinned, before:, after:, from:, #tag) out of a query."""
    q = q[:1000]
    parsed = ParsedQuery(text="")
    # An operator with a value that means nothing to it stays in the text, as words to look for.
    text = _squeeze(OPERATOR_RE.sub(lambda m: " " if _apply(parsed, m, today) else m[0], q))
    if not parsed.after and not parsed.before:
        for rx, kind in SPOKEN_DATES:
            if m := rx.search(text):
                parsed.after, parsed.before, label = _spoken_date(kind, m, today or date.today())
                parsed.understood.append((label, _squeeze(q.replace(m[0], " "))))
                text = _squeeze(text[:m.start()] + text[m.end():])
                break
    parsed.text = text
    return parsed


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _apply(parsed: ParsedQuery, m: re.Match, today: date | None) -> bool:
    """Set the filter an operator asks for. False when its value isn't one the operator takes."""
    if m[4]:
        parsed.tag = m[4]
        return True
    if m[5]:
        parsed.any_terms = True
        return True
    negate, key, value = m[1], m[2].lower(), m[3].strip('"')
    word = value.lower()
    match key:
        case "tag" if value == "*":
            parsed.tagged = not negate
        case "tag" if negate:
            parsed.exclude_tags.append(value)
        case "tag":
            parsed.tag = value
        case "intitle" | "title":
            parsed.title_words.append(value)
        case "todo":
            if word not in TODO_STATES:
                return False
            parsed.todo = TODO_STATES[word]
        case "created" | "updated":
            bound = _relative(value, today)
            if not bound:
                return False
            if key == "created":
                parsed.after = bound
            else:
                parsed.updated_after = bound
        case "has":
            if word not in HAS_ALIASES:
                return False
            parsed.has.append(HAS_ALIASES[word])
        case "in" | "notebook":
            parsed.notebook = value
        case "type" | "kind":
            if word not in KIND_ALIASES:
                return False
            parsed.kind = KIND_ALIASES[word]
            parsed.mime = MIME_ALIASES.get(word)
        case "is":
            if word not in ("pinned", "starred"):
                return False
            parsed.pinned = True
        case "before":
            parsed.before = _date_bound(value, end=False)
        case "after":
            parsed.after = _date_bound(value, end=True)
        case "from" | "source":
            parsed.source = word
    return True
