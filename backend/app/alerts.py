"""What a phone should alert someone about, and when: tasks at their time, the morning's summary, bookings, meetings, and
whatever modules add. The phone asks every quarter of an hour, even with the app closed, and does the alerting itself, so
an alert still comes when the connection is down."""

import logging
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from . import gcal, meetings, modules, reminders, task_watch, tasks
from .items import NotFound

log = logging.getLogger(__name__)

DAYS_AHEAD = 30
# A meeting's alert offers to transcribe it, so it comes near the start: at the last time asked for in Google within
# half an hour of it, or a few minutes before.
MEETING_MINUTES = 3
NEAR_MINUTES = 30
BOOKING_LEAD = timedelta(hours=1)


@dataclass(frozen=True)
class Alert:
    key: str
    """What it is called, the same each time it's asked for. A phone shows each key once, so something moved to another
    time needs that time in its key to alert again. One that is no longer returned isn't shown."""
    title: str
    text: str
    """`{time}` in it becomes the time of `starts`, as the phone's clock has it."""
    at: datetime
    """When. Without a time zone it's that time wherever the phone is: "at 3pm" stays 3pm on holiday."""
    url: str
    """The page it opens."""
    kind: str = ""
    """For a phone to leave out the kinds someone doesn't want, such as "event"."""
    starts: datetime | None = None
    meeting: str | None = None
    """The meeting it offers to transcribe."""
    task: str | None = None
    """The task its Done button ticks, along with `due`."""
    due: str | None = None


def upcoming(morning: str = "08:00", skip: frozenset[str] = frozenset(), now: datetime | None = None) -> list[dict]:
    """Every alert from the last day on, soonest first. The phone shows one that is a little late, if it only now heard
    of it, and drops the rest."""
    now = now or datetime.now().astimezone()
    found: list[Alert] = []
    for name, source in [("tasks", _tasks), ("days", lambda: _days(morning)), ("bookings", _bookings), ("meetings", _meetings),
                         *((m.name, m.alerts) for m in modules.on() if m.alerts)]:
        try:
            found += source()
        except Exception:
            # One that fails mustn't silence the others.
            log.exception("alerts: %s failed", name)
    kept = [a for a in found if a.kind not in skip and now - timedelta(days=1) <= a.at.astimezone() <= now + timedelta(days=DAYS_AHEAD)]
    return [{**asdict(a), "at": a.at.isoformat(), "starts": a.starts.isoformat() if a.starts else None}
            for a in sorted(kept, key=lambda a: a.at.astimezone())]


def _open_tasks() -> list[dict]:
    return [t for t in tasks.list_tasks() if not task_watch.quiet(t)]


def _tasks() -> Iterator[Alert]:
    for t in _open_tasks():
        if not t["time"]:
            continue
        at = datetime.fromisoformat(f"{t['due']}T{t['time']}")
        # Given a time that had already gone by: there is nothing to alert about.
        if datetime.fromisoformat(t["updated_at"]) >= at.astimezone():
            continue
        yield Alert(f"task:{t['id']}:{t['due']}T{t['time']}", t["text"], t["time"] + (f" · {t['list']}" if t["list"] else ""),
                    at, f"/tasks?task={t['id']}", kind="task", task=t["id"], due=t["due"])


def _days(morning: str) -> Iterator[Alert]:
    """One each morning with something due, saying what."""
    days: dict[str, list[tuple[str, str]]] = {}
    for r in reminders.upcoming(days_back=0):
        days.setdefault(r["due"], []).append((r["text"], f"/?item={r['item_id']}"))
    for t in _open_tasks():
        if t["due"]:
            days.setdefault(t["due"], []).append((f"{t['time']} {t['text']}" if t["time"] else t["text"], "/tasks"))
    for day, due in days.items():
        yield Alert(f"day:{day}", "Due today" if len(due) == 1 else f"{len(due)} things due today", "\n".join(text for text, _ in due),
                    datetime.fromisoformat(f"{day}T{morning}"), due[0][1] if len(due) == 1 else "/home", kind="day")


def _bookings() -> Iterator[Alert]:
    """An hour before anything with a time in its words, as bookings found in emails have: "Table: Luca · 19:30"."""
    said = [(r["due"], r["text"], f"/?item={r['item_id']}") for r in reminders.upcoming(days_back=0)]
    said += [(t["due"], t["text"], "/tasks") for t in _open_tasks() if t["due"] and not t["time"]]
    for due, text, url in said:
        if at := gcal.time_in(text):
            when = datetime.combine(date.fromisoformat(due), datetime.min.time()).replace(hour=at[0], minute=at[1])
            yield Alert(f"booking:{due}:{text}", "In an hour", text, when - BOOKING_LEAD, url, kind="booking")


def _meetings() -> Iterator[Alert]:
    if not gcal.connected():
        return
    found = [e for e in gcal.events_to_alert() if e.get("meeting") and not e["all_day"]]
    recorded = meetings.recorded_for([meetings._ref(e) for e in found])
    for e in found:
        if meetings._ref(e) in recorded:
            continue
        start = datetime.fromisoformat(e["start"])
        key = f"{e['id']}@{e['start']}"
        near = [m for m in e.get("alerts", []) if m <= NEAR_MINUTES]
        people = ", ".join((e.get("attendees") or [])[:4])
        yield Alert(f"meeting:{key}", e["title"], "Starts at {time}" + (f" with {people}" if people else "") + ". Transcribe it?",
                    start - timedelta(minutes=near[0] if near else MEETING_MINUTES), "/home?" + urlencode({"meeting": key}),
                    kind="meeting", starts=start, meeting=key)


def done(task_id: str, due: str | None) -> bool:
    """Ticks a task from its alert. An alert can be answered long after, so only if it's still open and still due that
    day: a repeating task ticked elsewhere has moved on, and would skip a turn."""
    try:
        task = tasks.get(task_id)
    except NotFound:
        return False
    if task["done"] or task["due"] != due:
        return False
    tasks.update(task_id, {"done": True, "due_was": due})
    return True

