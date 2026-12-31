"""Today for a home screen widget: what's next in the calendar and the things to do, in the order Home has them.

It covers the day after as well, so a phone that can't reach Harbour still has the right things to show in the morning.
"""

import json
import re
from datetime import date, datetime, time, timedelta

from . import day_plan, drive_index, gcal, reminders, task_watch, tasks
from .db import kv_get
from .importers import gdrive

DAYS = 2
# More than fits on any widget. How many there are in all goes with them.
MOST = 20


def build(day: date) -> dict:
    """`day` is the phone's date."""
    days = [day + timedelta(days=n) for n in range(DAYS)]
    dated = [r for r in reminders.upcoming() if r["due"] <= days[-1].isoformat()]
    todo = [_task(t) for t in task_watch.in_sight(tasks.list_tasks()) if t["due"]] + [_reminder(r) for r in dated if not r["event"]]
    calendar, events = _events(day, [r for r in dated if r["event"]])
    known = calendar["calendar"] and not calendar["calendar_error"]
    return {**calendar, "days": {d.isoformat(): _things(todo, d, events if known else None) for d in days}}


def tick(key: str, done: bool, due: str | None) -> None:
    """Tick something off, or take that back. `due` is the date it was shown with: a repeating task that has moved on
    since was already ticked for that date, and isn't ticked for the next."""
    kind, id = key.split(":", 1)
    if kind == "r":
        reminders.update(id, {"done": done})
    elif not done:
        tasks.untick(id, due)
    else:
        task = tasks.get(id)
        if not task["done"] and (not task["repeat"] or task["due"] == due):
            tasks.update(id, {"done": True})


# ---------- the calendar ----------


def _events(day: date, bookings: list[dict]) -> tuple[dict, list[dict]]:
    """What the widget shows of the calendar, and all the events that is from. Shown are those with a time
    that aren't over, soonest first. All-day ones are left out, as on Home."""
    found, error = [], False
    connected = gcal.connected()
    if connected:
        try:
            found = gcal.events(day, DAYS)
        except gdrive.DriveError:
            error = True
    now = datetime.now().astimezone()
    every = reminders.with_bookings(found, bookings, read=connected and not error)
    timed = [e for e in every
             if not e["all_day"] and datetime.fromisoformat(e["end"]).astimezone() > now]
    timed.sort(key=lambda e: datetime.fromisoformat(e["start"]).astimezone())
    return {
        "calendar": connected,
        # The phone keeps the events it had when the calendar couldn't be asked.
        "calendar_error": error,
        "events": [{
            "title": e["title"], "start": e["start"], "end": e["end"], "place": _place(e),
            "open": gcal.page_of(e["id"], e.get("account_id") or ""),
        } for e in timed[:MOST]],
    }, every


def _place(e: dict) -> str:
    """Where an event is, in few words. `place` in the calendar's agenda.ts says the same."""
    at = (e.get("location") or "").strip()
    if re.match(r"https?://", at) or (not at and e.get("call_url")):
        return "Video call"
    return at.split("\n")[0]


# ---------- things to do ----------


def _task(t: dict) -> dict:
    return {"key": f"t:{t['id']}", "text": t["text"], "due": t["due"], "time": t.get("time"),
            "priority": t["priority"], "open": f"/tasks?task={t['id']}",
            "plan": {"minutes": day_plan.minutes(t["text"]), "repeat": t["repeat"], "shared_by": t.get("shared_by")}}


def _reminder(r: dict) -> dict:
    return {"key": f"r:{r['id']}", "text": r["text"], "due": r["due"], "time": None,
            "priority": 0, "open": f"/?item={r['item_id']}", "plan": {"minutes": day_plan.USUAL, "reminder": True}}


def _things(todo: list[dict], day: date, events: list[dict] | None) -> dict:
    """What is due by `day`, in Home's order: `suggestedOrder` in home/day.ts, with what fits around the day's `events`
    first (day_plan.py), or else the order the person dragged them into, as `inChosenOrder` in MostImportant.tsx does."""
    iso = day.isoformat()

    def rank(e: dict) -> int:
        return e["priority"] or 4

    due = sorted((e for e in todo if e["due"] <= iso), key=lambda e: (rank(e), e["due"] >= iso))
    saved = json.loads(kv_get("today_order") or "{}")
    place = {key: n for n, key in enumerate(saved.get("keys", []))} if saved.get("day") == iso else {}
    order = sorted((e for e in due if e["key"] in place), key=lambda e: place[e["key"]])
    for e in due:
        if e["key"] not in place:
            at = next((n for n, other in enumerate(order) if rank(other) > rank(e)), len(order))
            order.insert(at, e)
    if events is not None and not place:
        now = max(datetime.now().astimezone(), datetime.combine(day, time()).astimezone())
        kept = day_plan.plan([{**e, **e["plan"]} for e in order], events, now)
        if kept is not None:
            order = [order[n] for n in kept] + [e for n, e in enumerate(order) if n not in kept]
    shown = order[:MOST]
    names = _file_names([e["text"] for e in shown])
    return {"count": len(order), "things": [{**{k: v for k, v in e.items() if k != "plan"}, "text": _without_addresses(e["text"], names)} for e in shown]}


DRIVE = re.compile(r"https?://(?:docs|drive)\.google\.com/[^\s<>()\"']*[^\s<>()\"'.,;:!?]", re.IGNORECASE)
DRIVE_ID = re.compile(r"/(?:d|folders)/(?!e/)([\w-]{10,200})|[?&]id=([\w-]{10,200})")


def _drive_id(url: str) -> str | None:
    m = DRIVE_ID.search(url)
    return (m[1] or m[2]) if m else None


def _file_names(texts: list[str]) -> dict[str, dict | None]:
    ids = [i for text in texts for url in DRIVE.findall(text) if (i := _drive_id(url))]
    return drive_index.names(list(dict.fromkeys(ids))) if ids else {}


def _without_addresses(text: str, names: dict[str, dict | None]) -> str:
    """Links to Drive files by the file's name, as everywhere else in Harbour."""
    return DRIVE.sub(lambda m: (names.get(_drive_id(m[0]) or "") or {}).get("name") or "Drive file", text)
