"""Plans that changed: bookings and appointments that were cancelled or moved.

Two signs. An email that says a booking was cancelled or moved, kept in `plan_changes` by email_dates. And the
calendar and booking confirmations: when a place's payments follow its appointments, it is only expected to be paid when there is an
appointment, so one cancelled or not yet booked isn't expected and one moved is expected on its new day. Reminders and Money's expected
payments both look here before showing something that may no longer be true.
"""

from datetime import date, timedelta

from . import gcal, place_names
from .db import connect, day_of


def _day(event: dict) -> date:
    return date.fromisoformat(event["start"][:10])


# One window of events serves every place, so the calendar is asked once (and then cached) per overview.
LOOK_BACK, LOOK_AHEAD = 120, 130


def booked(name: str, history: list[str], start: date, end: date, today: date) -> list[date] | None:
    """For a place whose payments follow its appointments (a calendar event or emailed booking for it on or next to
    a recent payment day): the days from `start` to `end` it has one booked, which may be none. None when neither
    says anything about the place, so its payments are expected by how often they come instead."""
    recent = sorted(date.fromisoformat(d) for d in history)[-3:]
    if not recent:
        return None
    days = [d for d, title in _bookings(today) if place_names.about(name, title)]
    if not any(abs((b - d).days) <= 1 for b in days for d in recent):
        return None
    return sorted({b for b in days if start <= b <= end and not any(abs((b - d).days) <= 1 for d in recent)})


def _bookings(today: date) -> list[tuple[date, str]]:
    """Appointments around today: calendar events, and bookings that confirmation emails left as reminders."""
    first, last = today - timedelta(days=LOOK_BACK), today + timedelta(days=LOOK_AHEAD)
    found = [(_day(e), e["title"]) for e in gcal.events_between(first, last)]
    with connect() as c:
        found += [(date.fromisoformat(r["due"]), r["text"]) for r in c.execute(
            """SELECT due, text FROM reminders r JOIN items i ON i.id = r.item_id
               WHERE r.source = 'email' AND i.trashed_at IS NULL AND r.due BETWEEN ? AND ?""",
            (first.isoformat(), last.isoformat()))]
    return found


def by_email(name: str, expected: date, since: date) -> tuple[str, date | None]:
    """What emails say about `name` around `expected`: a cancellation for that day (or, with no day given, one sent
    since `since`), or a move to another day."""
    with connect() as c:
        rows = c.execute("SELECT who, day, new_day, sent FROM plan_changes WHERE sent >= ? ORDER BY sent",
                         ((since - timedelta(days=1)).isoformat(),)).fetchall()
    found: tuple[str, date | None] = ("", None)
    for r in rows:
        if not place_names.about(name, r["who"]):
            continue
        if r["day"] and abs((date.fromisoformat(r["day"]) - expected).days) > 3:
            continue
        if not r["day"] and day_of(r["sent"]) > expected.isoformat():
            continue
        found = ("moved", date.fromisoformat(r["new_day"])) if r["new_day"] else ("gone", None)
    return found


def check(name: str, history: list[str], expected: date) -> tuple[str, date | None]:
    """Whether emails say something expected on `expected` is off: ("", None), ("gone", None) or ("moved", day)."""
    since = date.fromisoformat(max(history)) if history else expected - timedelta(days=31)
    return by_email(name, expected, since)
