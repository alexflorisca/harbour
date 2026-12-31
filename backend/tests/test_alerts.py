"""What phones are told to alert about. Google is faked."""

from datetime import UTC, date, datetime, time, timedelta

import pytest

from app import alerts, gcal, meetings, reminders, tasks
from app.db import connect
from app.importers import gdrive
from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401

NOW = datetime.combine(date.today(), time(12)).astimezone()
TODAY, TOMORROW = (NOW.date() + timedelta(days=n) for n in (0, 1))


class Google:
    def __init__(self):
        self.events, self.down = [], False

    def add(self, name, start: datetime | date, **more):
        kind = "dateTime" if isinstance(start, datetime) else "date"
        self.events.append({"id": name.lower(), "summary": name, "start": {kind: start.isoformat()}, "end": {kind: start.isoformat()},
                            "reminders": {"useDefault": True}, **more})

    def call(self, method, url, **kw):
        if self.down:
            raise gdrive.DriveError("Drive API 503")
        answer = {"items": self.events, "defaultReminders": [{"method": "popup", "minutes": 10}, {"method": "email", "minutes": 60}]}
        return type("Response", (), {"json": lambda _: answer})()


@pytest.fixture
def google(client, monkeypatch):  # noqa: F811
    google = Google()
    monkeypatch.setattr(gdrive, "call", google.call)
    monkeypatch.setattr(gcal, "accounts", lambda: [gdrive.MAIN])
    gcal.clear_cache()
    yield google
    gcal.clear_cache()


@pytest.fixture
def library(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(gcal, "accounts", lambda: [])
    with connect() as c:
        c.execute("DELETE FROM tasks")
        c.execute("DELETE FROM reminders")
    return client


def upcoming(kind, now=NOW, **kw):
    return [a for a in alerts.upcoming(now=now, **kw) if a["kind"] == kind]


def written(task, at: datetime):
    """As if the task was last changed then."""
    with connect() as c:
        c.execute("UPDATE tasks SET updated_at = ? WHERE id = ?", (at.astimezone(UTC).isoformat(), task["id"]))


def test_a_task_alerts_at_its_time_wherever_the_phone_is(library):
    t = tasks.add("Call the dentist", due=TOMORROW.isoformat(), time="15:00", list_name="Home")
    tasks.add("Some time tomorrow", due=TOMORROW.isoformat())
    [a] = upcoming("task")
    assert (a["at"], a["title"], a["text"], a["url"]) == (f"{TOMORROW}T15:00:00", "Call the dentist", "15:00 · Home", f"/tasks?task={t['id']}")

    tasks.update(t["id"], {"time": "16:00"})
    [moved] = upcoming("task")
    assert moved["key"] != a["key"], "a new time alerts again"
    tasks.update(t["id"], {"done": True})
    assert upcoming("task") == []


def test_one_just_missed_is_still_given_but_not_a_time_chosen_after_it_went_by(library):
    t = tasks.add("Leave for the station", due=TODAY.isoformat(), time="11:45")
    written(t, NOW - timedelta(minutes=30))
    assert [a["title"] for a in upcoming("task")] == ["Leave for the station"]
    written(t, NOW - timedelta(minutes=5))
    assert upcoming("task") == []


def test_done_on_an_alert_ticks_that_turn_of_a_repeating_task_once(library):
    t = tasks.add("Water the ferns", due=TODAY.isoformat(), time="09:00", repeat="1d")
    body = {"task": t["id"], "due": TODAY.isoformat()}
    assert library.post("/api/alerts/done", json=body).json() == {"done": True}
    assert tasks.get(t["id"])["due"] == TOMORROW.isoformat()
    assert library.post("/api/alerts/done", json=body).json() == {"done": False}
    assert tasks.get(t["id"])["due"] == TOMORROW.isoformat()
    tasks.delete(t["id"])
    # A phone sends it until it gets an answer, so a task that is gone has to have one.
    assert library.post("/api/alerts/done", json=body).json() == {"done": False}


def test_the_morning_says_what_is_due_and_bookings_come_an_hour_before(library):
    note = library.post("/api/items", json={"title": "Email from the clinic"}).json()["id"]
    reminders.add(note, TOMORROW.isoformat(), "Appointment with Clinic · 2:45pm")
    tasks.add("Call the plumber", due=TOMORROW.isoformat())
    tasks.add("Post the parcel", due=TOMORROW.isoformat(), time="10:00")
    [day] = upcoming("day", morning="07:30")
    assert (day["at"], day["title"], day["url"]) == (f"{TOMORROW}T07:30:00", "3 things due today", "/home")
    assert day["text"] == "Appointment with Clinic · 2:45pm\n10:00 Post the parcel\nCall the plumber"
    [booking] = upcoming("booking")
    assert (booking["at"], booking["url"]) == (f"{TOMORROW}T13:45:00", f"/?item={note}")


def test_events_alert_when_google_was_asked_to(google):
    start = NOW + timedelta(days=1)
    google.add("Dentist", start, location="1 High Street\nTown")
    google.add("Quiet", start, reminders={"useDefault": False})
    google.add("Flight", start, reminders={"useDefault": False, "overrides": [{"method": "popup", "minutes": 1440}, {"method": "popup", "minutes": 120}]})
    google.add("Holiday", TOMORROW)
    google.add("Bin day", TOMORROW, reminders={"useDefault": False, "overrides": [{"method": "popup", "minutes": 300}]})
    found = {(a["title"], datetime.fromisoformat(a["at"]).astimezone()): a for a in upcoming("event")}
    assert set(found) == {("Dentist", start - timedelta(minutes=10)), ("Flight", start - timedelta(days=1)), ("Flight", start - timedelta(hours=2)),
                          ("Bin day", datetime.combine(TODAY, time(19)).astimezone())}
    assert found["Dentist", start - timedelta(minutes=10)]["text"] == "At {time}, 1 High Street"
    assert found["Flight", start - timedelta(days=1)]["text"] == "Tomorrow at {time}"
    assert upcoming("event", skip=frozenset({"event"})) == []


def test_a_meeting_offers_to_be_transcribed_a_minute_before_it(google):
    start = NOW + timedelta(hours=3)
    google.add("Weekly plan", start, attendees=[{"displayName": "Sam"}, {"self": True}])
    google.add("Catch-up", start, attendees=[{"displayName": "Kim"}], reminders={"useDefault": False})
    google.add("Review", start, attendees=[{"displayName": "Lee"}], reminders={"useDefault": False, "overrides": [{"method": "popup", "minutes": 0}]})
    # What Google was asked for still comes, apart from one at the same moment as the offer.
    assert [(a["title"], datetime.fromisoformat(a["at"])) for a in upcoming("event")] == [("Weekly plan", start - timedelta(minutes=10))]
    found = {a["title"]: a for a in upcoming("meeting")}
    assert {t: datetime.fromisoformat(a["at"]) for t, a in found.items()} == dict.fromkeys(["Weekly plan", "Catch-up", "Review"], start - timedelta(minutes=1))
    assert found["Weekly plan"]["text"] == "Starts at {time} with Sam. Transcribe it?"
    meetings.plan("weekly plan", True)
    assert {a["title"]: a["text"].endswith("Transcribe it?") for a in upcoming("meeting")} == {"Weekly plan": False, "Catch-up": True, "Review": True}


def test_losing_google_for_a_while_keeps_the_alerts_already_known(google):
    google.add("Dentist", NOW + timedelta(days=1))
    assert len(upcoming("event")) == 1
    gcal.clear_cache()
    google.down = True
    assert len(upcoming("event")) == 1


def test_one_source_failing_leaves_the_others(library, monkeypatch):
    tasks.add("Call the dentist", due=TOMORROW.isoformat(), time="15:00")
    monkeypatch.setattr(reminders, "upcoming", lambda **_: 1 / 0)
    assert [a["title"] for a in upcoming("task")] == ["Call the dentist"]
