"""Events added by speaking or typing: "schedule lunch with Sam on Friday at 1". Typed, trips too."""

import re
from datetime import date, timedelta

from app import gcal, quickadd
from app.spoken import Spoken, Typed, as_day, as_time, day_and_time, time_in

from . import calendar, change, trips

_NEW = r"(?:add|create) (?:a|an)(?: new)?(?: calendar)? (?=event\b|appointment\b|meeting\b)"
_IN_CALENDAR = r"\s+(?:in|on|to|into) (?:the|my) (?:calendar|diary)\b"
_LEAD = re.compile(rf"^(?:{_NEW}|schedule )(?:(?:an? )?event\b(?: called| for| named)?\s*)?", re.IGNORECASE)
_AROUND = re.compile(rf"^(?:add|put) (?P<what>.+?){_IN_CALENDAR}(?P<when>.*)$", re.IGNORECASE)


def _read(request: str) -> list[dict]:
    if m := _LEAD.match(request):
        said = request[m.end():]
    elif m := _AROUND.match(request):
        said = m["what"] + " " + m["when"]
    else:
        return []
    at, minutes, rest = time_in(said)
    found = quickadd.parse(rest)
    title = found["text"].strip(" .,")
    # With no day or time it is something to arrange, so a task; so is a repeating one, which can't be added from here.
    if not title or found["repeat"] or not (at or found["due"]) or not gcal.connected():
        return []
    day = found["due"] or date.today().isoformat()
    return [{"text": title, "detail": day_and_time(day, at), "day": day, "at": at, "minutes": minutes or 60, **_where()}]


def _where() -> dict:
    """With several calendars, which one it goes to is shown and can be changed."""
    calendars = gcal.choices()
    return {"account": gcal.writer(), "calendars": calendars} if len(calendars) > 1 else {}


def _save(action: dict) -> None:
    day, minutes = date.fromisoformat(action["day"]), int(action.get("minutes") or 60)
    extra = {k: action[k] for k in ("last", "location", "repeat") if action.get(k)}
    if not extra:
        calendar.add_event(action["text"], day, action.get("at"), minutes, action.get("account"))
        return
    change.create({"title": action["text"], "day": day.isoformat(), "at": action.get("at"), "minutes": minutes,
                   "account": action.get("account"), **extra})


spoken = Spoken(kind="event", label="Event", read=_read, save=_save, names_people=True,
                starts=rf"{_NEW}|schedule (?:a|an|the|my)\b|(?:add|put) [^.;!?]+?{_IN_CALENDAR}")


# ---------- typed ----------

MOST_MINUTES = 24 * 60
# A task's way of writing how it repeats, as the event form's choices.
_REPEATS = {"1d": "daily", "wd": "weekdays", "1w": "weekly", "2w": "fortnightly", "1m": "monthly", "1y": "yearly"}


def _days(day: str, last: str | None) -> str:
    return f"{day_and_time(day)} to {day_and_time(last)}" if last else day_and_time(day)


def _event(f: dict) -> dict | None:
    at = as_time(f["time"])
    if not f["text"] or not (day := as_day(f["day"]) or (date.today().isoformat() if at else None)):
        return None
    last = as_day(f["last_day"])
    last = last if last and last > day and not at else None
    minutes = f["minutes"] if 0 < f["minutes"] <= MOST_MINUTES else 60
    repeat, place = _REPEATS.get(f["repeat"], ""), f["place"][:300]
    if f["repeat"] and not repeat:
        # "Every three weeks" isn't a choice for events, and adding it once would be wrong without saying so.
        return None
    length = f" for {minutes} min" if at and minutes != 60 else ""
    detail = " · ".join(x for x in (_days(day, last) + (f", {at}{length}" if at else ""), repeat.capitalize(), place) if x)
    return {"text": f["text"][:200], "detail": detail, "day": day, "at": at, "minutes": minutes, "last": last, "location": place,
            "repeat": repeat, **_where()}


def _trip(f: dict) -> dict | None:
    first, last = as_day(f["day"]), as_day(f["last_day"])
    if not f["text"] or not first or not last or not first <= last:
        return None
    if date.fromisoformat(last) - date.fromisoformat(first) >= timedelta(days=trips.MOST_DAYS):
        return None
    return {"text": f["text"][:100], "detail": _days(first, last if last != first else None), "day": first, "last": last}


def _save_trip(action: dict) -> str:
    trip = trips.add(action["text"][:100], action["day"], action["last"])
    return f"/trips/{trip['id']}"


typed = (
    Typed(kind="event", label="Event", read=_event, save=_save, offered=lambda: gcal.connected(), names_people=True, what=(
        "something at a set day, for the calendar: an appointment, a meeting, a party, a day off. text is its title, without "
        "the day or time. Fill in day, and time, minutes, last_day (all day over several days), repeat and place if they are "
        "given. Something with no day is a task")),
    Typed(kind="trip", label="Trip", read=_trip, save=_save_trip, what=(
        "a trip or holiday away, with its first and last day given. text is where to, as in \"Lisbon\"; day and last_day are "
        "its first and last days")),
)
