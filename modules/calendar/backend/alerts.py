"""Alerts before events, at the times asked for in Google Calendar."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta

from app import gcal
from app.alerts import MEETING_MINUTES, Alert


def alerts() -> list[Alert]:
    if not gcal.connected():
        return []
    return [a for e in gcal.events_to_alert() for a in _before(e)]


def _before(e: dict) -> Iterator[Alert]:
    # An all-day event's day begins at midnight wherever the phone is.
    start = datetime.fromisoformat(e["start"][:10] if e["all_day"] else e["start"])
    place = f", {e['location'].splitlines()[0]}" if e.get("location") else ""
    for minutes in e.get("alerts", []):
        # A meeting has its own alert just before it, with a button to transcribe it.
        if e.get("meeting") and minutes <= MEETING_MINUTES:
            continue
        at = start - timedelta(minutes=minutes)
        yield Alert(f"event:{e['id']}@{e['start']}:{minutes}", e["title"], _when(e["all_day"], start.date(), at.date()) + place,
                    at, gcal.page_of(e["id"], e.get("account_id") or ""), kind="event", starts=None if e["all_day"] else start)


def _when(all_day: bool, day: date, said_on: date) -> str:
    away = (day - said_on).days
    name = "Today" if away == 0 else "Tomorrow" if away == 1 else f"{day:%A} {day.day} {day:%B}"
    if all_day:
        return f"{name}, all day"
    return "At {time}" if away == 0 else f"{name} at {{time}}"
