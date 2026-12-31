"""Reading a task as it is typed or spoken: "call the plumber tomorrow #home" is "call the plumber", due tomorrow, on the
Home list. The app reads tasks the same way as they are typed, in frontend/src/lib/quickadd.ts."""

import re
from datetime import date, datetime, time, timedelta

from .months import MONTHS
from .shopping_words import ADDING, JOTTED, ONTO

WEEKDAYS = {
    "mon": 0, "monday": 0, "tue": 1, "tues": 1, "tuesday": 1, "wed": 2, "weds": 2, "wednesday": 2, "thu": 3,
    "thur": 3, "thurs": 3, "thursday": 3, "fri": 4, "friday": 4, "sat": 5, "saturday": 5, "sun": 6, "sunday": 6,
}
_WD = "|".join(sorted(WEEKDAYS, key=len, reverse=True))
# Short forms that are also everyday words ("sun cream", "sat nav") only count as days after on/by/due/for/this.
_WD_BARE = "|".join(sorted((w for w in WEEKDAYS if w not in {"sun", "sat", "wed"}), key=len, reverse=True))
_MON = "|".join(sorted(MONTHS, key=len, reverse=True))
_ORD = r"(\d{1,2})(?:st|nd|rd|th)?"
# A date phrase is optionally led by "on", "by", "due" or "for".
_LEAD = r"(?:(?:on|by|due|for)\s+)?"
# A part of the day said after a date ("monday morning"), taken out with it. It settles whether "at 8" is
# the morning or the evening, and is never a time itself.
_PART = r"(?:\s+(?:morning|afternoon|evening|night))?"


def _future(day: int, month: int, year: int | None, today: date) -> date | None:
    """The date, in the given year or else the next time it comes round (a date earlier this year means next year)."""
    try:
        d = date(year or today.year, month, day)
    except ValueError:
        return None
    if year is None and d < today:
        try:
            d = date(today.year + 1, month, day)
        except ValueError:
            return None
    return d


def _month_start(day: date, months: int = 1) -> date:
    """The first of the month this many months after the day's."""
    month = day.month - 1 + months
    return date(day.year + month // 12, month % 12 + 1, 1)


def _in(g: tuple, today: date) -> date | None:
    n = int(g[0]) if g[0].isdigit() else NUMBERS[g[0].lower()]
    unit = g[1].lower()
    if unit.startswith("day"):
        return today + timedelta(days=n)
    if unit.startswith("week"):
        return today + timedelta(weeks=n)
    if unit.startswith("fortnight"):
        return today + timedelta(weeks=2 * n)
    return _on_day(_month_start(today, n), today.day)


def _on_day(month: date, day: int) -> date:
    """That day of the month, or the last day of a shorter one."""
    last = (_month_start(month) - timedelta(days=1)).day
    return month.replace(day=min(day, last))


def _iso(g: tuple, today: date) -> date | None:
    try:
        return date(int(g[0]), int(g[1]), int(g[2]))
    except ValueError:
        return None


def _period_end(g: tuple, today: date) -> date:
    if (g[0] or g[1]).lower() in ("year", "eoy"):
        return date(today.year, 12, 31)
    return _month_start(today) - timedelta(days=1)


def _next_weekend(g: tuple, today: date) -> date:
    # The Saturday after this weekend's; said on a Sunday, the coming Saturday.
    return today + timedelta(days=((5 - today.weekday()) % 7 or 7) + (7 if today.weekday() < 5 else 0))


def _weekend(g: tuple, today: date) -> date:
    # Said on a Sunday, the weekend is today.
    return today if today.weekday() == 6 else today + timedelta(days=(5 - today.weekday()) % 7)


def _weekday(g: tuple, today: date) -> date:
    # The coming one; on that day itself, a week today, since "friday" said on a Friday means the next one.
    return today + timedelta(days=(WEEKDAYS[g[0].lower()] - today.weekday()) % 7 or 7)


def _next_weekday(g: tuple, today: date) -> date:
    # That day in next week (weeks start on Monday).
    return today + timedelta(days=7 - today.weekday() + WEEKDAYS[g[0].lower()])


def _day_month(g: tuple, today: date) -> date | None:
    return _future(int(g[0]), MONTHS[g[1].lower()], int(g[2]) if g[2] else None, today)


def _month_day(g: tuple, today: date) -> date | None:
    return _day_month((g[1], g[0], g[2]), today)


def _slashed(g: tuple, today: date) -> date | None:
    year = int(g[2]) if g[2] else None
    if year is not None and year < 100:
        year += 2000
    return _future(int(g[0]), int(g[1]), year, today)


# Ways of saying a date, and what each means. Tried in order; the first that matches wins.
DATES = [
    (rf"{_LEAD}(\d{{4}})-(\d{{2}})-(\d{{2}})", _iso),
    (rf"{_LEAD}(today|tonight|this (?:morning|afternoon|evening))", lambda g, today: today),
    (rf"{_LEAD}(?:the\s+)?day\s+after\s+(?:tomorrow|tmrw|tmr){_PART}", lambda g, today: today + timedelta(days=2)),
    (rf"{_LEAD}(tomorrow|tmrw|tmr){_PART}", lambda g, today: today + timedelta(days=1)),
    (r"in\s+(\d{1,3}|a|an|one|two|three)\s+(day|days|week|weeks|fortnight|fortnights|month|months)", _in),
    (rf"{_LEAD}(?:the\s+)?end\s+of\s+(?:the\s+)?(month|year)|(eom|eoy)", _period_end),
    (rf"{_LEAD}next\s+week", lambda g, today: today + timedelta(days=7 - today.weekday())),
    (rf"{_LEAD}next\s+month", lambda g, today: _month_start(today)),
    (rf"{_LEAD}next\s+weekend", _next_weekend),
    (rf"{_LEAD}(?:this\s+)?weekend", _weekend),
    # "sat 2 jan" is the date; the day's name only goes with it.
    (rf"{_LEAD}(?:{_WD}),?\s+(?:the\s+)?{_ORD}\s+(?:of\s+)?({_MON})(?:\s+(\d{{4}}))?", _day_month),
    (rf"{_LEAD}(?:{_WD}),?\s+({_MON})\s+{_ORD}(?:,?\s+(\d{{4}}))?", _month_day),
    (rf"{_LEAD}(?:{_WD}),?\s+(\d{{1,2}})/(\d{{1,2}})(?:/(\d{{2,4}}))?", _slashed),
    (rf"{_LEAD}next\s+({_WD}){_PART}", _next_weekday),
    (rf"(?:on|by|due|for|this)\s+({_WD}){_PART}", _weekday),
    (rf"({_WD_BARE}){_PART}", _weekday),
    (rf"{_LEAD}{_ORD}\s+(?:of\s+)?({_MON})(?:\s+(\d{{4}}))?", _day_month),
    (rf"{_LEAD}({_MON})\s+{_ORD}(?:,?\s+(\d{{4}}))?", _month_day),
    (rf"{_LEAD}(\d{{1,2}})/(\d{{1,2}})(?:/(\d{{2,4}}))?", _slashed),
]
DATES_COMPILED = [(re.compile(rf"(?<![\w#/-]){p}(?![\w/-])", re.IGNORECASE), resolve) for p, resolve in DATES]
# "!1" or "p1" is top priority, down to "!3"/"p3"; 0 is none.
PRIORITY_RE = re.compile(r"(?<!\S)(?:!|p)([1-3])(?!\S)", re.IGNORECASE)
LIST_RE = re.compile(r"(?<!\S)#([^\W\d_][\w-]*)")
NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3}
UNITS = {"day": "d", "week": "w", "month": "m", "year": "y"}
REPEATS = [
    (r"every\s+week\s*day|every\s+work\s*day|weekdays|every\s+mon(?:day)?\s*(?:to|-|–)\s*fri(?:day)?", "wd"),
    (r"every\s+day|daily", "1d"),
    (r"every\s+([1-9]\d{0,2})\s+(day|week|month|year)s?", None),
    (r"every\s+other\s+(day|week|month|year)", None),
    (rf"every\s+other\s+({_WD})", "2w-day"),
    (rf"(?:on\s+)?the\s+{_ORD}\s+(?:day\s+)?of\s+(?:every|each)\s+month", "1m-day"),
    (rf"(?:every|each)\s+month\s+on\s+the\s+{_ORD}|monthly\s+on\s+the\s+{_ORD}", "1m-day"),
    (r"every\s+fortnight|fortnightly", "2w"),
    (r"every\s+week|weekly", "1w"),
    (r"every\s+month|monthly", "1m"),
    (r"every\s+year|yearly|annually", "1y"),
    (rf"every\s+({_WD}){_PART}", None),
]
REPEATS_COMPILED = [(re.compile(rf"(?<![\w#/-])(?:{p})(?![\w/-])", re.IGNORECASE), code) for p, code in REPEATS]


# "every monday and wednesday", "sat or sun": more than one date or repeat can say. The words stay in the task, which is
# for the first of those days.
_SEVERAL = re.compile(rf"(?<![\w#/-])(every\s+)?(?:{_WD})(?:\s*(?:,|&|\band\b|\bor\b)\s*(?:and\s+|or\s+)?(?:{_WD}))+(?![\w/-])", re.IGNORECASE)


def _first_of(m: re.Match, today: date) -> date:
    """The first of several weekdays, today included for "every"."""
    named = re.findall(rf"\b(?:{_WD})\b", m[0], re.IGNORECASE)
    ahead = [(WEEKDAYS[w.lower()] - today.weekday()) % 7 or (0 if m[1] else 7) for w in named]
    return today + timedelta(days=min(ahead))


def _repeat(m: re.Match, code: str | None, today: date) -> tuple[str, date | None]:
    """The repeat code for a match, and the first date when the phrase implies one ("every friday")."""
    g = m.groups()
    if code == "2w-day":
        return "2w", today + timedelta(days=(WEEKDAYS[g[0].lower()] - today.weekday()) % 7)
    if code == "1m-day":
        # The next time that day of the month comes round, today included; the last day of a shorter month.
        wanted = int(next(x for x in g if x))
        month = today.replace(day=1)
        first = _on_day(month, wanted)
        return "1m", first if first >= today else _on_day(_month_start(month), wanted)
    if code == "wd":
        # Weekdays start on the coming weekday, not a Saturday.
        return code, today + timedelta(days=max(0, 7 - today.weekday()) if today.weekday() > 4 else 0)
    if code:
        return code, None
    if g[0].isdigit():
        return f"{int(g[0])}{UNITS[g[1].lower()]}", None
    if g[0].lower() in UNITS:
        return f"2{UNITS[g[0].lower()]}", None
    # Every <weekday>: the coming one, or today if it is that day.
    return "1w", today + timedelta(days=(WEEKDAYS[g[0].lower()] - today.weekday()) % 7)


_HOURS = {w: n for n, w in enumerate(
    ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"), 1)}
_HOUR = rf"(\d{{1,2}}|{'|'.join(_HOURS)})"
_HALF = r"([ap])\.?m\.?"
# The end of "3pm to 4pm", which a task has no use for.
_UNTIL = r"(?:\s*(?:-|–|to|until)\s*\d{1,2}(?:[:.]\d{2})?\s*[ap]\.?m\.?)?"


def _soon(g: tuple) -> int:
    """Minutes from now in "in 20 minutes" or "in half an hour"."""
    if not g[0]:
        return 30
    n = int(g[0]) if g[0].isdigit() else NUMBERS[g[0].lower()]
    return n * (60 if g[1].lower().startswith("h") else 1)


# Ways of saying a time, tried in order. Each names what its groups are; see _time.
TIMES = [(kind, re.compile(rf"(?<![\w#/:.£$€-])(?:{p})(?![\w/-]|[:.]\d|\s*[-–]\s*\d)", re.IGNORECASE)) for kind, p in [
    ("soon", r"in\s+(?:half\s+an\s+hour|(\d{1,3}|a|an|one|two|three)\s+(minutes?|mins?|hours?|hrs?))"),
    ("past", rf"(?:(?:at|by)\s+)?(half|quarter)\s+(past|to)\s+{_HOUR}(?:\s*{_HALF})?"),
    ("noon", r"(?:at|by)\s+(?:noon|midday)"),
    ("half", rf"(?:(?:at|by|from|for|@)\s*)?(\d{{1,2}})(?:[:.](\d{{2}}))?\s*{_HALF}{_UNTIL}"),
    ("clock", r"(?:at|by|from|@)\s*(\d{1,2}):(\d{2})"),
    # Without "at" it could be a score or a verse, so it has to be beside a date: "tomorrow 15:00".
    ("beside", r"(\d{1,2}):(\d{2})"),
    ("hour", rf"(?:at|@)\s*{_HOUR}(\s*o['’]?clock|\s+in\s+the\s+(?:morning|afternoon|evening)|\s+at\s+night)?"),
]]
# What can follow "at 7" for it to be a time: "dinner at 7 with Sam", but not "look at 7 houses".
_GOES_ON = re.compile(r"\s+(?:with|about|for|to|and)\s+\D", re.IGNORECASE)


def _hour(hour: str, half: str | None, said: str) -> int | None:
    """The hour of the day. With no am or pm, 1 to 7 is the afternoon unless the morning is mentioned, and the evening
    makes any hour a late one. "07:30" is how a 24-hour clock writes it, so it's taken as it is."""
    h = _HOURS.get(hour.lower()) or int(hour)
    if h > 23 or (half and not 1 <= h <= 12):
        return None
    if half:
        return h % 12 + (12 if half.lower() == "p" else 0)
    if hour.startswith("0"):
        return h
    if re.search(r"\b(?:evening|night|tonight)\b", said, re.IGNORECASE):
        return h + 12 if h < 12 else h
    return h + 12 if 1 <= h <= 7 and not re.search(r"\bmorning\b", said, re.IGNORECASE) else h


def _time(text: str, said: str, spans: list[tuple[int, int]], now: datetime) -> tuple[datetime | time, tuple[int, int]] | None:
    """The time in `text`, which is `said` with the date, repeat and list (at `spans`) blanked out, and where it is.
    A moment for "in 20 minutes", otherwise a time of day."""
    def beside(at: int, step: int) -> bool:
        while 0 <= at < len(text) and said[at].isspace():
            at += step
        return any(start <= at < end for start, end in spans)

    for kind, rx in TIMES:
        for m in rx.finditer(text):
            g = m.groups()
            if kind == "soon":
                # On the minute, so it's never a little early.
                return (now + timedelta(minutes=_soon(g), seconds=59)).replace(second=0, microsecond=0), m.span()
            minute = 0
            if kind == "noon":
                h = 12
            elif kind == "past":
                h = _hour(g[2], g[3], said)
                if h is not None:
                    past = h * 60 + (30 if g[0].lower() == "half" else 15) * (1 if g[1].lower() == "past" else -1)
                    h, minute = past // 60 % 24, past % 60
            elif kind == "hour":
                rest = text[m.end():]
                if not (g[1] or not rest.strip(" .,;!") or beside(m.end(), 1) or _GOES_ON.match(rest)):
                    continue
                h = _hour(g[0], None, said)
            else:
                if kind == "beside" and not (beside(m.start() - 1, -1) or beside(m.end(), 1)):
                    continue
                h, minute = _hour(g[0], g[2] if kind == "half" else None, said), int(g[1] or 0)
            if h is not None and minute < 60:
                return time(h, minute), m.span()
    return None


def next_due(due: date, repeat: str, day: int | None = None) -> date:
    """The date after `due` that a repeating task next comes round. `day` is the day of the month it was set for,
    so a task on the 31st goes back to the 31st after a short month rather than staying on the 28th."""
    if repeat == "wd":
        d = due + timedelta(days=1)
        while d.weekday() > 4:
            d += timedelta(days=1)
        return d
    n, unit = int(repeat[:-1]), repeat[-1]
    if unit == "d":
        return due + timedelta(days=n)
    if unit == "w":
        return due + timedelta(weeks=n)
    return _on_day(_month_start(due, n if unit == "m" else 12 * n), day or due.day)


def _find_list(text: str, known: list[str]) -> tuple[str, int, int] | None:
    """The #list in the text, with where it starts and ends. A list that already exists can have spaces in its name
    ("#home improvements"), so after a # the longest such name wins; otherwise the list is one word, with - for
    spaces ("#home-improvements")."""
    for m in re.finditer(r"(?<!\S)#", text):
        after = text[m.end():]
        for name in sorted(known, key=len, reverse=True):
            for form in {name, name.replace(" ", "-")}:
                if after[:len(form)].casefold() == form.casefold() and not re.match(r"[\w-]", after[len(form):len(form) + 1]):
                    return name, m.start(), m.end() + len(form)
    if m := LIST_RE.search(text):
        return m.group(1).replace("-", " "), m.start(), m.end()
    return None


def next_at(at: time, now: datetime | None = None) -> date:
    """The day a time said without one is for: today, or tomorrow once it has gone by."""
    now = now or datetime.now()
    return now.date() + timedelta(days=0 if at > now.time() else 1)


def parse(text: str, today: date | None = None, known_lists: list[str] | None = None, now: datetime | None = None) -> dict:
    """Split quick-add text into the task, a due date, a time, a repeat and a list. Returns {"text", "due", "time",
    "repeat", "list", "priority"}. `known_lists` are the lists that exist, whose names may have spaces."""
    now = now or (datetime.combine(today, time()) if today else datetime.now())
    today = now.date()
    said = text
    spans: list[tuple[int, int]] = []

    def take(start: int, end: int) -> None:
        # Blanked rather than cut, so words on either side don't run together and places still line up.
        nonlocal text
        spans.append((start, end))
        text = text[:start] + " " * (end - start) + text[end:]

    # The list comes out first, so a list called "next week" isn't read as a date.
    lst = None
    if (m := JOTTED.search(text)) or (ADDING.match(text) and (m := ONTO.search(text))):
        # "shopping-onions", or "add onions to the shopping list".
        lst = "Shopping"
        take(*m.span())
        if m.start():
            take(*ADDING.match(text).span())
    elif found := _find_list(text, known_lists or []):
        lst = found[0]
        take(*found[1:])
    repeat = None
    first = None
    kept = text
    if several := _SEVERAL.search(text):
        text = text[:several.start()] + "\x00" * len(several[0]) + text[several.end():]
    for rx, code in REPEATS_COMPILED:
        if m := rx.search(text):
            repeat, first = _repeat(m, code, today)
            take(*m.span())
            break
    due = None
    for rx, resolve in DATES_COMPILED:
        m = rx.search(text)
        if m and (d := resolve(m.groups(), today)):
            due = d
            take(*m.span())
            break
    if several:
        text = text[:several.start()] + kept[several.start():several.end()] + text[several.end():]
        due = due or _first_of(several, today)
    if repeat and not due:
        due = first or today
    priority = 0
    if m := PRIORITY_RE.search(text):
        priority = int(m.group(1))
        take(*m.span())
    at = None
    if timed := _time(text, said, spans, now):
        at, span = timed
        if isinstance(at, datetime):
            due, at = at.date(), at.time()
        due = due or next_at(at, now)
        take(*span)
    return {"text": re.sub(r"\s+", " ", text).strip(" ,;-").lstrip(" :"), "due": due.isoformat() if due else None,
            "time": f"{at:%H:%M}" if at else None, "repeat": repeat, "list": lst, "priority": priority}
