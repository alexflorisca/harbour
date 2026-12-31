"""Dates to act on: found in items by auto-organise or added by hand, listed as upcoming and as a calendar feed.

Two kinds. Most are things to do by a day ("Pay: water bill"), ticked off like tasks. Bookings (appointments,
flights, stays, tables, tickets) are events instead: nothing to tick, shown with the day's events, and gone from
upcoming once they have happened.
"""

import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
from datetime import date, datetime, timedelta

from . import tasks
from .config import get_settings
from .db import connect, kv_get, kv_set, new_id, now, transaction
from .items import NotFound

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _valid_date(value: str) -> str | None:
    if not DATE_RE.fullmatch(value or ""):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def replace_auto(c: sqlite3.Connection, item_id: str, found: list[dict]) -> None:
    """Swap an item's open automatic reminders for the ones just found; done and hand-added ones stay."""
    c.execute("DELETE FROM reminders WHERE item_id = ? AND source = 'auto' AND done = 0", (item_id,))
    earliest = (date.today() - timedelta(days=1)).isoformat()
    for d in found:
        due = _valid_date(d.get("date", ""))
        text = (d.get("what") or "").strip()[:200]
        if due and text and due >= earliest:
            c.execute(
                "INSERT OR IGNORE INTO reminders (id, item_id, due, text, source, created_at) VALUES (?, ?, ?, ?, 'auto', ?)",
                (new_id(), item_id, due, text, now()),
            )


# How email_dates words a booking: "Appointment with Willow Yoga · 15:00", "Flight BA117: Your booking",
# "Check out: Hotel Rossi". Deadlines it finds read "Pay: …", "Reply: …", "Renew: …" and stay things to do.
BOOKING = re.compile(r"^(?:(?:Flight(?: [A-Z0-9]{3,8})?|Train|Hotel|Table|Car hire|Appointment|Tickets)(?: with |: | back: )"
                     r"|(?:Check out|Return the car): )")
# What the id of a booking shown as an event starts with. Google's own have no colon.
BOOKING_ID = "reminder:"
# How long a booking with a time is taken to last, like an event added to Google Calendar from one.
EVENT_MINUTES = 60
# How long a task with a time takes up in the calendar feed.
TASK_MINUTES = 30


def is_event(text: str) -> bool:
    return bool(BOOKING.match(text or ""))


def _row(r: sqlite3.Row) -> dict:
    from .gcal import time_in

    d = dict(r)
    d["done"] = bool(d["done"])
    d["event"] = is_event(d["text"])
    at = time_in(d["text"]) if d["event"] else None
    d["time"] = f"{at[0]:02d}:{at[1]:02d}" if at else None
    return d


def happened(r: dict, at: datetime | None = None) -> bool:
    """Whether a booking is over: an earlier day, or today once its time and an hour have gone by."""
    if not r["event"]:
        return False
    at = at or datetime.now()
    today = at.date().isoformat()
    if r["due"] != today:
        return r["due"] < today
    if not r["time"]:
        return False
    start = datetime.fromisoformat(f"{r['due']}T{r['time']}")
    return at >= start + timedelta(minutes=EVENT_MINUTES)


def as_event(r: dict) -> dict:
    """A booking shaped like a Google Calendar event, so it shows with the day's events and opens like them."""
    title = r["text"].split(" · ")[0]
    if r["time"]:
        start = datetime.fromisoformat(f"{r['due']}T{r['time']}").astimezone()
        when = {"all_day": False, "start": start.isoformat(), "end": (start + timedelta(minutes=EVENT_MINUTES)).isoformat()}
    else:
        when = {"all_day": True, "start": r["due"], "end": (date.fromisoformat(r["due"]) + timedelta(days=1)).isoformat()}
    return {"id": f"{BOOKING_ID}{r['id']}", "title": title, **when, "location": None, "link": None,
            "item_id": r["item_id"], "reminder_id": r["id"]}


def booking(event_id: str) -> dict | None:
    """The reminder that `as_event` made an event of, by that event's id. None when it's gone."""
    with connect() as c:
        row = c.execute(f"{SELECT} AND r.id = ?", (event_id.removeprefix(BOOKING_ID),)).fetchone()
    return r if row and (r := _row(row))["event"] else None


def in_calendar(r: dict, events: list[dict], read: bool = True) -> bool:
    """Whether Google Calendar already shows this booking: it was added from here, or an event that day is for the
    same place ("Willow Yoga" for "Appointment with Willow Yoga Studio"). One added from here still counts when it isn't
    among `events`, as it may have been moved or deleted there, but not when Google's events couldn't be `read`."""
    from . import place_names

    if r.get("calendar_link") and read:
        return True
    head = r["text"].split(" · ")[0]
    head = head.split(" with ", 1)[1] if " with " in head else head.split(": ", 1)[-1]
    return any(e["start"][:10] == r["due"] and (place_names.about(e["title"], head) or place_names.about(head, e["title"])) for e in events)


def with_bookings(events: list[dict], rows: list[dict], read: bool = True) -> list[dict]:
    """Calendar events plus the bookings among `rows` that the calendar doesn't already have, all-day first, then
    by start. `read` is whether Google's events could be read."""
    extra = [as_event(r) for r in rows if r["event"] and not r["done"] and not in_calendar(r, events, read)]
    return sorted([*events, *extra], key=lambda e: (not e["all_day"], e["start"] if e["all_day"] else
                                                     datetime.fromisoformat(e["start"]).astimezone().isoformat()))


SELECT = """SELECT r.id, r.item_id, r.due, r.text, r.done, r.source, r.created_at, r.calendar_link, i.title AS item_title, i.kind AS item_kind, i.source AS item_source
            FROM reminders r JOIN items i ON i.id = r.item_id WHERE i.trashed_at IS NULL"""


def for_item(c: sqlite3.Connection, item_id: str) -> list[dict]:
    return [_row(r) for r in c.execute(f"{SELECT} AND r.item_id = ? ORDER BY r.due", (item_id,))]


def upcoming(include_done: bool = False, days_back: int = 7, limit: int = 200, past_events: bool = False) -> list[dict]:
    """Open reminders from a week ago onwards (so recently missed ones still show), soonest first. Bookings that
    have happened are left out unless `past_events`: there is nothing to catch up on."""
    since = (date.today() - timedelta(days=days_back)).isoformat()
    sql = f"{SELECT} AND r.due >= ?" + ("" if include_done else " AND r.done = 0") + " ORDER BY r.due, r.created_at LIMIT ?"
    with connect() as c:
        rows = [_row(r) for r in c.execute(sql, (since, limit))]
    at = datetime.now()
    return rows if past_events else [r for r in rows if not happened(r, at)]


def bookings_on(day: date) -> list[dict]:
    """The bookings on a day, today or later, that haven't happened yet."""
    return [r for r in upcoming(days_back=0) if r["event"] and r["due"] == day.isoformat()]


def add(item_id: str, due: str, text: str, reminder_id: str | None = None) -> dict:
    due_ok = _valid_date(due)
    if not due_ok or not text.strip():
        raise ValueError("a reminder needs a date (YYYY-MM-DD) and some text")
    with transaction() as c:
        if not c.execute("SELECT 1 FROM items WHERE id = ? AND trashed_at IS NULL", (item_id,)).fetchone():
            raise NotFound(item_id)
        rid = reminder_id or new_id()
        if there := c.execute(f"{SELECT} AND r.id = ?", (rid,)).fetchone():
            return _row(there)
        c.execute(
            "INSERT OR IGNORE INTO reminders (id, item_id, due, text, source, created_at) VALUES (?, ?, ?, ?, 'manual', ?)",
            (rid, item_id, due_ok, text.strip()[:200], now()),
        )
        # The same one ticked off before is wanted again.
        c.execute("UPDATE reminders SET done = 0 WHERE item_id = ? AND due = ? AND text = ?", (item_id, due_ok, text.strip()[:200]))
        row = c.execute(f"{SELECT} AND r.item_id = ? AND r.due = ? AND r.text = ?", (item_id, due_ok, text.strip()[:200])).fetchone()
    return _row(row)


def update(reminder_id: str, changes: dict) -> dict:
    sets, params = [], []
    if "done" in changes and changes["done"] is not None:
        sets.append("done = ?")
        params.append(int(bool(changes["done"])))
    if changes.get("due"):
        due = _valid_date(changes["due"])
        if not due:
            raise ValueError("dates are YYYY-MM-DD")
        sets.append("due = ?")
        params.append(due)
    if (changes.get("text") or "").strip():
        sets.append("text = ?")
        params.append(changes["text"].strip()[:200])
    with transaction() as c:
        if sets:
            # A reminder whose date or wording the user changed is theirs now, so re-organising won't remove it.
            # Ticking it off isn't an edit.
            mine = ", source = 'manual'" if changes.get("due") or changes.get("text") else ""
            c.execute(f"UPDATE reminders SET {', '.join(sets)}{mine} WHERE id = ?", (*params, reminder_id))
        row = c.execute(f"{SELECT} AND r.id = ?", (reminder_id,)).fetchone()
    if not row:
        raise NotFound(reminder_id)
    return _row(row)


_calendar_lock = threading.Lock()


def add_to_calendar(reminder_id: str, recall_url: str, account: str | None = None) -> dict:
    """Put the reminder in Google Calendar once; asking again returns the event already made."""
    with _calendar_lock:  # A double tap would otherwise make two events.
        return _add_to_calendar(reminder_id, recall_url, account)


def _add_to_calendar(reminder_id: str, recall_url: str, account: str | None) -> dict:
    from . import gcal
    from .scheduler import queue_once

    with connect() as c:
        row = c.execute(f"{SELECT} AND r.id = ?", (reminder_id,)).fetchone()
    if not row:
        raise NotFound(reminder_id)
    if row["calendar_link"]:
        return _row(row)
    event = gcal.add(row["text"], date.fromisoformat(row["due"]),
                     f"{row['item_title'] or ''}\n{recall_url}?item={row['item_id']}".strip(), account=account)
    # Search and Ask read their own copy of the calendar.
    queue_once("calendar_sync", priority=-3)
    with transaction() as c:
        c.execute("UPDATE reminders SET calendar_link = ? WHERE id = ?", (event["link"], reminder_id))
        return _row(c.execute(f"{SELECT} AND r.id = ?", (reminder_id,)).fetchone())


def delete(reminder_id: str) -> None:
    with connect() as c:
        c.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))


# ---------- calendar feed ----------


def feed_token() -> str:
    """A token for the calendar feed URL, which calendar apps fetch without a login. Derived from the app token so
    the app token itself never appears in a URL; empty when Harbour has no token."""
    from . import accounts, tenant

    secret = get_settings().app_token
    if accounts.enabled() and not (secret and tenant.is_owner()):
        # Everyone but the owner (whose feed predates accounts) gets a key of their own.
        key = kv_get("calendar_feed_key")
        if not key:
            key = secrets.token_hex(16)
            kv_set("calendar_feed_key", key)
        return key
    if not secret:
        return ""
    return hmac.new(secret.encode(), b"recall-calendar-feed", hashlib.sha256).hexdigest()[:32]


def _ics_escape(text: str) -> str:
    text = re.sub(r"\r\n?", "\n", text)
    # Any other control character could start a new line or property in the feed.
    text = re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", " ", text)
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def ics() -> str:
    base = get_settings().public_url.rstrip("/")
    stamp = now().replace("-", "").replace(":", "").split("+")[0] + "Z"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Harbour//Reminders//EN", "X-WR-CALNAME:Harbour", "CALSCALE:GREGORIAN"]
    for r in upcoming(days_back=90, limit=1000, past_events=True):
        if r["time"]:
            # Floating local time: the hour the booking says, wherever the calendar is.
            start = datetime.fromisoformat(f"{r['due']}T{r['time']}")
            when = [f"DTSTART:{start:%Y%m%dT%H%M%S}", f"DTEND:{start + timedelta(minutes=EVENT_MINUTES):%Y%m%dT%H%M%S}"]
        else:
            end = (date.fromisoformat(r["due"]) + timedelta(days=1)).isoformat().replace("-", "")
            when = [f"DTSTART;VALUE=DATE:{r['due'].replace('-', '')}", f"DTEND;VALUE=DATE:{end}"]
        lines += [
            "BEGIN:VEVENT",
            f"UID:{r['id']}@recall",
            f"DTSTAMP:{stamp}",
            *when,
            f"SUMMARY:{_ics_escape(r['text'])}",
            f"DESCRIPTION:{_ics_escape(r['item_title'] or '')}",
            f"URL:{base}/?item={r['item_id']}",
            "END:VEVENT",
        ]
    since = (date.today() - timedelta(days=90)).isoformat()
    for t in tasks.list_tasks(limit=5000):
        if not t["due"] or t["due"] < since:
            continue
        if t["time"]:
            start = datetime.fromisoformat(f"{t['due']}T{t['time']}")
            when = [f"DTSTART:{start:%Y%m%dT%H%M%S}", f"DTEND:{start + timedelta(minutes=TASK_MINUTES):%Y%m%dT%H%M%S}"]
        else:
            end = (date.fromisoformat(t["due"]) + timedelta(days=1)).isoformat().replace("-", "")
            when = [f"DTSTART;VALUE=DATE:{t['due'].replace('-', '')}", f"DTEND;VALUE=DATE:{end}"]
        lines += [
            "BEGIN:VEVENT",
            f"UID:task-{t['id']}@recall",
            f"DTSTAMP:{stamp}",
            *when,
            *([_rrule(t["repeat"])] if t["repeat"] else []),
            f"SUMMARY:{_ics_escape(t['text'])}",
            f"DESCRIPTION:{_ics_escape(t['list'] or 'Task')}",
            f"URL:{base}/tasks",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def _rrule(repeat: str) -> str:
    if repeat == "wd":
        return "RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"
    freq = {"d": "DAILY", "w": "WEEKLY", "m": "MONTHLY", "y": "YEARLY"}[repeat[-1]]
    return f"RRULE:FREQ={freq};INTERVAL={int(repeat[:-1])}"
