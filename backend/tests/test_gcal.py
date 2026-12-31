"""Google Calendar on Today, and reminders added as events. Google is faked."""

from datetime import date, timedelta

import pytest

from app import gcal
from app.importers import gdrive
from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401


# What Google answers when asked about the calendar itself: Harbour's permission covers only its events.
NOT_COVERED = "Drive API 403: Request had insufficient authentication scopes."


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


@pytest.fixture
def calendar(monkeypatch):
    sent = []

    def call(method, url, **kw):
        sent.append((method, url, kw))
        if url.endswith("/calendars/primary"):
            raise gdrive.DriveError(NOT_COVERED)
        if method == "POST":
            return FakeResponse({"id": "e1", "summary": kw["json"]["summary"], "start": kw["json"]["start"],
                                 "end": kw["json"]["end"], "htmlLink": "https://calendar.google.com/e1"})
        return FakeResponse({"timeZone": "Europe/London", "items": [
            {"id": "a", "summary": "Dentist", "start": {"dateTime": "2026-12-06T09:30:00Z"}, "end": {"dateTime": "2026-12-06T10:00:00Z"}},
            {"id": "b", "summary": "Gone", "status": "cancelled", "start": {"date": "2026-12-06"}, "end": {"date": "2026-12-07"}},
        ]})

    monkeypatch.setattr(gdrive, "call", call)
    monkeypatch.setattr(gcal, "accounts", lambda: [gdrive.MAIN])
    gcal._cache.clear()
    from app import tenant

    tenant.state("calendar_zones", dict).clear()
    return sent


def test_times_are_read_from_reminder_text():
    assert gcal.time_in("Appointment with Clinic · 2:45pm") == (14, 45)
    assert gcal.time_in("Flight BA117: booking · 08:25 · ref XK7Q2P") == (8, 25)
    assert gcal.time_in("Pay: Water bill (Water Co)") is None


def test_today_lists_events_and_skips_cancelled_ones(calendar, client):
    body = client.get("/api/calendar/today").json()
    assert body["connected"] and [e["title"] for e in body["events"]] == ["Dentist"]
    client.get("/api/calendar/today")
    assert len(calendar) == 1, "the second look comes from the cache"



def test_a_failing_calendar_is_not_asked_again_on_every_visit(calendar, client, monkeypatch):
    def refused(method, url, **kw):
        calendar.append(url)
        raise gdrive.DriveError("Drive API 403: Calendar API has not been used in this project")

    monkeypatch.setattr(gdrive, "call", refused)
    for _ in range(2):
        body = client.get("/api/calendar/today").json()
        assert body["events"] == [] and "Google Calendar 403" in body["error"]
    assert len(calendar) == 1

def test_a_reminder_goes_in_the_calendar_once(calendar, client):
    from app import items
    from app.db import transaction

    soon = date.today() + timedelta(days=3)
    with transaction() as c:
        item = items.create_item(c, kind="document", title="Booking", source="gmail")
        c.execute("INSERT INTO reminders (id, item_id, due, text, source, created_at) VALUES "
                  "('r1', ?, ?, 'Appointment with Clinic · 2:45pm', 'email', '2026-01-01')", (item, soon.isoformat()))
    first = client.post("/api/reminders/r1/calendar").json()
    assert first["calendar_link"] == "https://calendar.google.com/e1"
    posted = [kw["json"] for m, _, kw in calendar if m == "POST"][0]
    assert posted["summary"] == "Appointment with Clinic"
    assert posted["start"] == {"dateTime": f"{soon.isoformat()}T14:45:00", "timeZone": "Europe/London"}
    client.post("/api/reminders/r1/calendar")
    assert sum(m == "POST" for m, _, _ in calendar) == 1


@pytest.mark.parametrize("said, status, words", [
    (NOT_COVERED, 403, "Reconnect Google in Settings"),
    ("Drive API 503: Backend Error", 502, "isn't answering right now"),
])
def test_why_a_booking_was_not_added_is_said_in_words(calendar, client, monkeypatch, said, status, words):
    def refused(method, url, **kw):
        raise gdrive.DriveError(said)

    _reminder(client, "r2", (date.today() + timedelta(days=3)).isoformat(), "Appointment with Clinic · 2:45pm")
    monkeypatch.setattr(gdrive, "call", refused)
    r = client.post("/api/reminders/r2/calendar")
    assert r.status_code == status and words in r.json()["detail"]
    assert not client.get("/api/reminders").json()[0]["calendar_link"]


def test_tomorrow_has_its_own_events_and_bookings(calendar, client):
    tomorrow = date.today() + timedelta(days=1)
    _reminder(client, "r3", tomorrow.isoformat(), "Appointment with Clinic · 2:45pm")
    body = client.get("/api/calendar/tomorrow").json()
    assert body["connected"] and "Appointment with Clinic" in [e["title"].split(" · ")[0] for e in body["events"]]
    assert len(calendar) == 1 and tomorrow.isoformat() in str(calendar[0][2])
    assert all("Clinic" not in e["title"] for e in client.get("/api/calendar/today").json()["events"])


def test_without_calendar_today_still_loads(client, monkeypatch):
    monkeypatch.setattr(gcal, "accounts", lambda: [])
    today = client.get("/api/calendar/today").json()
    assert (today["connected"], today["events"]) == (False, [])
    assert client.post("/api/reminders/r1/calendar").status_code == 400


# ---------- bookings are events ----------

def _reminder(client, rid: str, due: str, text: str) -> None:
    from app.db import connect, now

    note = client.post("/api/items", json={"title": "Booking email", "body_html": "<p>Booked</p>"}).json()
    with connect() as c:
        c.execute("INSERT INTO reminders (id, item_id, due, text, source, created_at) VALUES (?, ?, ?, ?, 'email', ?)",
                  (rid, note["id"], due, text, now()))


def test_bookings_are_events_and_deadlines_are_not():
    from app.reminders import is_event

    for text in ["Appointment with Willow Yoga Studio · 15:00", "Flight BA117: Your booking · 08:25 · ref XK7Q2P",
                 "Hotel with Hotel Rossi", "Check out: Hotel Rossi", "Train back: Trip to York", "Tickets: Hamlet"]:
        assert is_event(text), text
    for text in ["Pay: Water bill (Water Co)", "Reply: Party invite", "Renew: Passport", "Table tennis kit", "MOT due"]:
        assert not is_event(text), text


def test_a_booking_is_gone_from_upcoming_once_it_has_happened(client):
    from datetime import datetime

    from app import reminders

    today = date.today()
    _reminder(client, "past", (today - timedelta(days=2)).isoformat(), "Appointment with Willow Yoga Studio · 15:00")
    _reminder(client, "missed", (today - timedelta(days=2)).isoformat(), "Pay: Water bill")
    _reminder(client, "next", (today + timedelta(days=4)).isoformat(), "Appointment with Willow Yoga Studio · 15:00")
    got = {r["id"]: r for r in client.get("/api/reminders").json()}
    assert set(got) == {"missed", "next"}, "a missed deadline still shows; a past appointment doesn't"
    assert got["next"]["event"] and got["next"]["time"] == "15:00" and not got["missed"]["event"]

    row = got["next"] | {"due": today.isoformat()}
    assert not reminders.happened(row, datetime.combine(today, datetime.min.time()).replace(hour=15, minute=30))
    assert reminders.happened(row, datetime.combine(today, datetime.min.time()).replace(hour=16, minute=1))
    untimed = row | {"time": None}
    assert not reminders.happened(untimed, datetime.combine(today, datetime.min.time()).replace(hour=23))


@pytest.fixture
def todays_calendar(monkeypatch):
    today = date.today().isoformat()

    def call(method, url, **kw):
        return FakeResponse({"items": [{"id": "a", "summary": "Willow Yoga", "start": {"dateTime": f"{today}T23:30:00"},
                                        "end": {"dateTime": f"{today}T23:59:00"}, "htmlLink": "https://calendar.google.com/a"}]})

    monkeypatch.setattr(gdrive, "call", call)
    monkeypatch.setattr(gcal, "accounts", lambda: [gdrive.MAIN])
    gcal._cache.clear()


def test_todays_bookings_show_with_the_days_events_once(todays_calendar, client):
    today = date.today().isoformat()
    _reminder(client, "same", today, "Appointment with Willow Yoga Studio · 23:30")
    _reminder(client, "other", today, "Table with Dishoom")
    events = client.get("/api/calendar/today").json()["events"]
    assert [e["title"] for e in events] == ["Table with Dishoom", "Willow Yoga"], "the calendar's own event wins"
    assert events[0]["all_day"] and events[0]["item_id"] and events[0]["link"] is None


def test_the_calendar_page_shows_bookings_as_events(todays_calendar, client):
    today = date.today().isoformat()
    _reminder(client, "same", today, "Appointment with Willow Yoga Studio · 23:30")
    _reminder(client, "other", today, "Table with Dishoom · 23:45")
    _reminder(client, "todo", today, "Pay: Water bill")
    day = client.get(f"/api/calendar/days?start={today}&days=1").json()["days"][0]
    assert [e["title"] for e in day["events"]] == ["Willow Yoga", "Table with Dishoom"]
    assert [r["text"] for r in day["reminders"]] == ["Pay: Water bill"]


def test_the_feed_gives_a_booking_its_time(client):
    from app import reminders

    due = date.today() + timedelta(days=3)
    _reminder(client, "r1", due.isoformat(), "Appointment with Willow Yoga Studio · 2:45pm")
    assert f"DTSTART:{due:%Y%m%d}T144500" in reminders.ics()
