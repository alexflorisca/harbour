"""Which of today's tasks fit in the day around what's in the calendar.

Home works the same thing out for itself, so that it is right at once and offline: `planDay` in pages/home/plan.ts.
Both are tested on backend/tests/day_plans.json. How long a task takes is guessed only here, from its words.
"""

import re
from datetime import datetime, time, timedelta

# When people get things done. Before it the day hasn't started, and after it what is left can wait.
DAY_STARTS, DAY_ENDS = time(8), time(21)
# Getting to an event, or back to what one was doing.
AROUND_AN_EVENT = timedelta(minutes=15)
# Of the hours without an event, how much goes on the list. The rest goes on meals, travel and everything else.
SHARE = 0.5
# However free the day is, more than this isn't a plan.
MOST = 5
# With no more than this there is nothing to choose between.
FEW = 3

QUICK, USUAL, LONG = 15, 30, 90
_CALL = re.compile(r"(?:please )?(?:call|ring|phone)\b", re.IGNORECASE)
_QUICK = re.compile(
    r"(?:please )?(?:e?-?mail|text|message|reply|answer|pay|book|order|post|send|check|renew|cancel|confirm|ask|tell|remind|"
    r"print|sign|water|feed|charge|return|thank|rsvp|look up|take out|put out|bins?)\b", re.IGNORECASE)
_LONG = re.compile(
    r"(?:please )?(?:write|draft|plan|prepare|clean|tidy|sort out|declutter|paint|decorate|build|assemble|install|revise|study|"
    r"research|organi[sz]e|pack|garden|mow|finish|design|do (?:the |my )?(?:tax|accounts|garden))", re.IGNORECASE)
_SAID = re.compile(r"\b(\d{1,3})\s?(minutes?|mins?|hours?|hrs?)\b", re.IGNORECASE)


def is_call(text: str) -> bool:
    return bool(_CALL.match(text))


def minutes(text: str) -> int:
    """About how long a task takes: what it says ("read for 20 minutes"), or a guess from the word it starts with."""
    if said := _SAID.search(text):
        long = int(said[1]) * (60 if said[2][0] in "hH" else 1)
        return min(max(long, 5), 8 * 60)
    if _LONG.match(text):
        return LONG
    return QUICK if is_call(text) or _QUICK.match(text) else USUAL


def with_effort(tasks: list[dict]) -> list[dict]:
    return [{**t, "minutes": minutes(t["text"]), "call": is_call(t["text"])} for t in tasks]


def room(events: list[dict], now: datetime) -> float:
    """How many minutes of the rest of the day could go on tasks. Counted from the last half hour, so that the plan
    doesn't change while it is being looked at."""
    now = now.replace(minute=now.minute // 30 * 30, second=0, microsecond=0)
    start = max(now, datetime.combine(now, DAY_STARTS, now.tzinfo))
    end = datetime.combine(now, DAY_ENDS, now.tzinfo)
    free, at = timedelta(), start
    busy = sorted((_local(e["start"], now) - AROUND_AN_EVENT, _local(e["end"], now) + AROUND_AN_EVENT)
                  for e in events if not e["all_day"])
    for begins, ends in busy:
        if begins > at:
            free += max(min(begins, end) - at, timedelta())
        at = max(at, ends)
    free += max(end - at, timedelta())
    return free.total_seconds() / 60 * SHARE


def _local(value: str, now: datetime) -> datetime:
    at = datetime.fromisoformat(value)
    return at.replace(tzinfo=now.tzinfo) if at.tzinfo is None else at.astimezone(now.tzinfo)


def fixed(e: dict, today: str) -> bool:
    """Whether it belongs to today, so it is never offered for another day: it has a time, comes round, is a reminder,
    matters most, or is on someone else's list."""
    return bool(e.get("reminder") or e.get("repeat") or e.get("priority") == 1 or e.get("shared_by")
                or (e.get("time") and e["due"] == today))


def plan(entries: list[dict], events: list[dict], now: datetime) -> list[int] | None:
    """Which of the day's `entries`, most important first, to do today, by their places. None when they all fit."""
    left = room(events, now)
    if len(entries) <= FEW or sum(e["minutes"] for e in entries) <= left:
        return None
    today = now.date().isoformat()
    kept = [n for n, e in enumerate(entries) if fixed(e, today)]
    left -= sum(entries[n]["minutes"] for n in kept)
    for n, e in enumerate(entries):
        if n not in kept and len(kept) < MOST and e["minutes"] <= left:
            kept.append(n)
            left -= e["minutes"]
    return sorted(kept) or [0]
