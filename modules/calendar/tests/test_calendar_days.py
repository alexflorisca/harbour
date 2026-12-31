"""The calendar's days: Google events (faked), dated tasks and reminders, and time kept clear."""

import pytest
import requests
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    from app.config import get_settings

    for key, value in {
        "HARBOUR_DATA_DIR": str(tmp_path), "HARBOUR_AI": "off", "HARBOUR_APP_TOKEN": "", "HARBOUR_STORAGE_BACKEND": "local",
        "HARBOUR_TRANSCRIPTION": "local", "HARBOUR_LAYOUT": "off", "HARBOUR_AUTO_TITLES": "off",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("HARBOUR_LOCAL_STORAGE_PATH", raising=False)
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app

    init_db()
    yield TestClient(app)
    get_settings.cache_clear()


class FakeResponse:
    def __init__(self, data):
        self.data, self.content = data, b"{}"

    def json(self):
        return self.data


@pytest.fixture
def google(monkeypatch):
    from app import gcal, tenant
    from app.importers import gdrive
    from app.modules.calendar.backend import calendar

    sent = []
    pages = [
        {"items": [
            {"id": "a", "summary": "Dentist", "start": {"dateTime": "2026-12-14T09:30:00+00:00"},
             "end": {"dateTime": "2026-12-14T10:00:00+00:00"}},
            {"id": "b", "summary": "Gone", "status": "cancelled", "start": {"date": "2026-12-14"}, "end": {"date": "2026-12-15"}},
        ], "nextPageToken": "p2", "timeZone": "Europe/London"},
        {"items": [{"id": "c", "summary": "Lisbon", "start": {"date": "2026-12-15"}, "end": {"date": "2026-12-18"}}]},
    ]

    def call(method, url, **kw):
        sent.append((method, url, kw))
        if url.endswith("/calendars/primary"):
            raise gdrive.DriveError("Drive API 403: Request had insufficient authentication scopes.")
        if method == "POST":
            body = kw["json"]
            return FakeResponse({"id": "new", "summary": body["summary"], "start": body["start"], "end": body["end"]})
        return FakeResponse(pages[1] if kw["params"].get("pageToken") else pages[0])

    monkeypatch.setattr(gdrive, "call", call)
    monkeypatch.setattr(gcal, "accounts", lambda: [gdrive.MAIN])
    calendar._cache.clear()
    tenant.state("calendar_zones", dict).clear()
    return sent


def test_days_bring_events_tasks_and_reminders_together(client, google):
    client.post("/api/tasks", json={"text": "Post the card", "due": "2026-12-14"})
    client.post("/api/tasks", json={"text": "Someday", "due": None})
    item = client.post("/api/items", json={"title": "Bill", "body_html": "<p>x</p>"}).json()
    client.post(f"/api/items/{item['id']}/reminders", json={"due": "2026-12-16", "text": "Pay the bill"})

    got = client.get("/api/calendar/days", params={"start": "2026-12-14", "days": 7}).json()
    assert got["connected"] is True and len(got["days"]) == 7
    by_day = {d["day"]: d for d in got["days"]}
    assert [e["title"] for e in by_day["2026-12-14"]["events"]] == ["Dentist"]
    assert [t["text"] for t in by_day["2026-12-14"]["tasks"]] == ["Post the card"]
    # An all-day event ending on the 18th covers the 15th to the 17th.
    assert [d for d, v in by_day.items() if any(e["title"] == "Lisbon" for e in v["events"])] == [
        "2026-12-15", "2026-12-16", "2026-12-17"]
    assert [r["text"] for r in by_day["2026-12-16"]["reminders"]] == ["Pay the bill"]


def test_kept_clear_time_stays_in_recall(client, google):
    assert client.put("/api/calendar/clear/2026-12-19/evening").status_code == 204
    client.put("/api/calendar/clear/2026-12-19/day")
    client.delete("/api/calendar/clear/2026-12-19/day")
    assert client.put("/api/calendar/clear/2026-12-19/morning").status_code == 422

    days = client.get("/api/calendar/days", params={"start": "2026-12-19", "days": 1}).json()["days"]
    assert days[0]["clear"] == ["evening"]
    assert all(method == "GET" for method, *_ in google)


def test_a_new_event_goes_to_google_at_its_time_or_all_day(client, google):
    timed = client.post("/api/calendar/events", json={"title": "Call Sam", "day": "2026-12-15", "at": "14:30", "minutes": 30})
    assert timed.status_code == 201 and timed.json()["title"] == "Call Sam"
    body = [kw["json"] for method, _, kw in google if method == "POST"][0]
    assert body["start"] == {"dateTime": "2026-12-15T14:30:00", "timeZone": "Europe/London"}
    assert body["end"]["dateTime"] == "2026-12-15T15:00:00"

    client.post("/api/calendar/events", json={"title": "Holiday", "day": "2026-12-24"})
    body = [kw["json"] for method, _, kw in google if method == "POST"][1]
    assert body["start"] == {"date": "2026-12-24"} and body["end"] == {"date": "2026-12-25"}
    assert client.post("/api/calendar/events", json={"title": "x", "day": "2026-12-24", "at": "25:00"}).status_code == 422


@pytest.mark.parametrize("why", [ConnectionError("no route"), None])
def test_a_moment_without_google_leaves_the_days_as_they_were(client, google, monkeypatch, why):
    from app import gcal
    from app.importers import gdrive

    def days(start, count):
        r = client.get("/api/calendar/days", params={"start": start, "days": count})
        return r.status_code, r.json()

    before = days("2026-12-14", 7)[1]
    assert "error" not in before and "kept" not in before

    def down(*a, **kw):
        raise requests.ConnectionError(str(why)) if why else gdrive.DriveError("Drive API 503: Backend Error")

    monkeypatch.setattr(gdrive, "call", down)
    gcal.clear_cache()
    during = days("2026-12-14", 7)[1]
    assert during["days"] == before["days"] and during["kept"] and during["error"]
    # A day of those opened by itself has only its own.
    [tuesday] = days("2026-12-15", 1)[1]["days"]
    assert [e["title"] for e in tuesday["events"]] == ["Lisbon"]
    # A refusal isn't a moment without it: what it had may no longer be Harbour's to show.
    monkeypatch.setattr(gdrive, "call", lambda *a, **kw: (_ for _ in ()).throw(gdrive.DriveError("Drive API 403: Not allowed")))
    refused = days("2026-12-14", 7)[1]
    assert not refused["days"][0]["events"] and "kept" not in refused


def test_without_google_the_days_still_show_tasks(client):
    client.post("/api/tasks", json={"text": "Post the card", "due": "2026-12-14"})
    got = client.get("/api/calendar/days", params={"start": "2026-12-14", "days": 2}).json()
    assert got["connected"] is False
    assert got["days"][0]["tasks"][0]["text"] == "Post the card"
    assert client.post("/api/calendar/events", json={"title": "x", "day": "2026-12-14"}).status_code == 400


def test_a_new_event_google_fails_on_reads_as_words(client, google, monkeypatch):
    from app.importers import gdrive

    def failing(message):
        def call(method, url, **kw):
            if method == "GET":
                return FakeResponse({"timeZone": "Europe/London"})
            raise gdrive.DriveError(message)
        return call

    monkeypatch.setattr(gdrive, "call", failing("Drive API 503: Backend Error"))
    got = client.post("/api/calendar/events", json={"title": "Call Sam", "day": "2026-12-15"})
    assert got.status_code == 502 and got.json()["detail"] == "Google Calendar isn't answering right now. Try again in a moment."

    monkeypatch.setattr(gdrive, "call", failing("Drive API 400: Invalid start time."))
    assert client.post("/api/calendar/events", json={"title": "Call Sam", "day": "2026-12-15"}).json()["detail"] == "Invalid start time."


def test_a_spoken_event_needs_a_day_or_time_and_is_added_once_checked(client, google):
    from datetime import date, timedelta

    from app.modules.calendar.backend.spoken import spoken

    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    for said in ("schedule lunch with Sam tomorrow at 1 for 45 minutes", "put lunch with Sam in my calendar tomorrow at 1 for 45 minutes",
                 "add an event called lunch with Sam tomorrow at 1 for 45 minutes"):
        [action] = spoken.read(said)
        assert (action["text"], action["day"], action["at"], action["minutes"]) == ("lunch with Sam", tomorrow, "13:00", 45)
    # Something still to arrange is a task.
    assert spoken.read("schedule a haircut") == [] and spoken.read("make an appointment with the dentist tomorrow") == []

    actions = client.post("/api/voice/plan", json={"text": "schedule lunch with Sam tomorrow at 1"}).json()["actions"]
    assert actions[0]["detail"] == "Tomorrow, 13:00"
    assert client.post("/api/voice/apply", json={"actions": actions}).json()["failed"] == []
    [body] = [kw["json"] for method, _, kw in google if method == "POST"]
    assert body["summary"] == "Lunch with Sam" and body["start"]["dateTime"] == f"{tomorrow}T13:00:00"
