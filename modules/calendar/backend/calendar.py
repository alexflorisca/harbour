"""What is on each day: Google Calendar events, open tasks due that day and open reminders, plus the time kept clear.
Bookings among the reminders are shown as events, unless the calendar already has them.

Kept-clear time is Harbour's own: a day or an evening marked as not for plans. It is never sent to Google.
"""

from datetime import date, datetime, timedelta

from app import gcal, mentions, shared_lists, tenant
from app import reminders as reminders_
from app.db import connect, now, transaction
from app.importers import gdrive
from app.reminders import SELECT as REMINDERS
from app.tasks import SELECT as TASKS

MAX_DAYS = 84
# The page asks for six weeks at a time and is opened often; a short cache keeps it quick.
CACHE_SECONDS = 120
_cache = gcal.keep(CACHE_SECONDS)


def _events(start: date, days: int) -> tuple[list[dict], str | None]:
    """The events, and why any of them are only what the calendar last had."""
    key = f"{tenant.key()}:{start}:{days}"
    hit = _cache.fresh(key)
    if hit is not None:
        return hit
    asked = _cache.cleared
    begin = datetime.combine(start, datetime.min.time()).astimezone()
    missed: list[Exception] = []
    found = gcal.gather(begin, begin + timedelta(days=days), missed=missed), _said(missed[0]) if missed else None
    # One that couldn't be read is tried again the next time.
    if not missed:
        _cache.put(key, found, asked)
    return found


def _said(e: Exception) -> str:
    return str(e).replace("Drive API", "Google Calendar") if isinstance(e, gdrive.DriveError) else "Couldn't reach Google Calendar"


def _days_of(event: dict, start: date, end: date) -> list[str]:
    """The days an event is on within [start, end). All-day events end on the day after their last."""
    first = date.fromisoformat(event["start"][:10])
    if event["all_day"]:
        last = date.fromisoformat(event["end"][:10]) - timedelta(days=1)
    else:
        finish = datetime.fromisoformat(event["end"]).astimezone()
        last = (finish - timedelta(microseconds=1)).date()
        first = datetime.fromisoformat(event["start"]).astimezone().date()
    days, d = [], max(first, start)
    while d <= min(last, end - timedelta(days=1)):
        days.append(d.isoformat())
        d += timedelta(days=1)
    return days or ([first.isoformat()] if start <= first < end else [])


def days(start: date, count: int) -> dict:
    """Each day from `start` for `count` days, with its events, tasks, reminders, kept-clear parts and any trip it is part of."""
    end = start + timedelta(days=count)
    out = {(start + timedelta(days=n)).isoformat(): {"events": [], "tasks": [], "reminders": [], "clear": [], "trips": []}
           for n in range(count)}
    result: dict = {"version": gcal.version(), "connected": gcal.connected()}
    read = result["connected"]
    if read:
        try:
            events, missed = _events(start, count)
            if missed:
                result["error"], result["kept"] = missed, True
            for e in events:
                for d in _days_of(e, start, end):
                    out[d]["events"].append(e)
        except gdrive.DriveError as e:
            read = False
            result["error"] = _said(e)
    from . import trips

    span = (start.isoformat(), end.isoformat())

    def tasks_due(only: str | None) -> list[dict]:
        kept, params = (" AND t.list = ? COLLATE NOCASE", (*span, only)) if only else ("", span)
        with connect() as c:
            return [dict(r) for r in c.execute(f"{TASKS} WHERE t.done = 0 AND t.due >= ? AND t.due < ?{kept} "
                                               "ORDER BY t.time IS NULL, t.time, t.priority = 0, t.priority, t.created_at", params)]

    for t in mentions.in_tasks(sorted(shared_lists.gather(tasks_due), key=lambda t: t["time"] or "24")):
        out[t["due"]]["tasks"].append({k: t[k] for k in ("id", "text", "time", "mentions")})
    with connect() as c:
        bookings: dict[str, list[dict]] = {}
        for row in c.execute(f"{REMINDERS} AND r.done = 0 AND r.due >= ? AND r.due < ? ORDER BY r.created_at", span):
            r = reminders_._row(row)
            if r["event"]:
                bookings.setdefault(r["due"], []).append(r)
            else:
                out[r["due"]]["reminders"].append({"id": r["id"], "text": r["text"], "item_id": r["item_id"]})
        for r in c.execute("SELECT day, part FROM calendar_clear WHERE day >= ? AND day < ? ORDER BY part", span):
            out[r["day"]]["clear"].append(r["part"])
        for t in trips.between(c, start.isoformat(), (end - timedelta(days=1)).isoformat()):
            for d in out:
                if t["first"] <= d <= t["last"]:
                    out[d]["trips"].append(t)
    for d, rows in bookings.items():
        out[d]["events"] = reminders_.with_bookings(out[d]["events"], rows, read)
    result["days"] = [{"day": d, **v} for d, v in out.items()]
    return result


def add_event(title: str, day: date, at: str | None, minutes: int, account: str | None = None) -> dict:
    """An event on the primary calendar of `account`, or of the one new events go to: at `at` ("HH:MM") for `minutes`, or all
    day."""
    from . import change

    return change.create({"title": title, "day": day.isoformat(), "at": at, "minutes": minutes, "account": account})


def changed() -> None:
    """Forget the days kept, after a change to an event."""
    gcal.clear_cache()


def set_clear(day: str, part: str, clear: bool) -> None:
    with transaction() as c:
        if clear:
            c.execute("INSERT OR IGNORE INTO calendar_clear (day, part, created_at) VALUES (?, ?, ?)", (day, part, now()))
        else:
            c.execute("DELETE FROM calendar_clear WHERE day = ? AND part = ?", (day, part))
