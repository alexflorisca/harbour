"""Changes made in Google itself, noticed within seconds, so that nothing kept of the calendar goes out of date."""

from datetime import UTC, datetime, timedelta

import pytest
from test_calendar_days import FakeResponse, client  # noqa: F401


def stamp(at):
    return at.isoformat(timespec="milliseconds").replace("+00:00", "Z")


@pytest.fixture
def google(monkeypatch):
    """A calendar that says when each event last changed, and lists deleted ones only to `updatedMin`, as Google does."""
    from app import gcal, tenant
    from app.importers import gdrive

    long_ago = datetime.now(UTC) - timedelta(days=9)

    class Google:
        held: dict = {}
        refuse = None
        during = None

        def put(self, event_id, title, **more):
            self.held[event_id] = {"id": event_id, "summary": title, "updated": stamp(datetime.now(UTC)),
                                   "start": {"dateTime": "2027-03-04T12:00:00+00:00"},
                                   "end": {"dateTime": "2027-03-04T13:00:00+00:00"}, **more}

    google = Google()
    google.held = {}
    google.put("lunch", "Lunch", updated=stamp(long_ago))

    def call(method, url, params=None, **kw):
        if google.refuse:
            raise gdrive.DriveError(google.refuse)
        events = list(google.held.values())
        if since := params.get("updatedMin"):
            changed = [e for e in events if datetime.fromisoformat(e["updated"]) >= datetime.fromisoformat(since)]
            # Of a deleted event Google says only that it's gone, not when.
            return FakeResponse({"items": [{"id": e["id"], "etag": e["updated"], "status": "cancelled"}
                                           if e.get("status") == "cancelled" else e for e in changed]})
        found = FakeResponse({"timeZone": "UTC", "items": [e for e in events if e.get("status") != "cancelled"]})
        if google.during:
            google.during()
        return found

    monkeypatch.setattr(gdrive, "call", call)
    monkeypatch.setattr(gcal, "accounts", lambda: [gdrive.MAIN])
    tenant.state("calendar_seen", dict).clear()
    gcal.clear_cache()
    yield google
    tenant.state("calendar_seen", dict).clear()
    gcal.clear_cache()


def day(client):  # noqa: F811
    got = client.get("/api/calendar/days", params={"start": "2027-03-04", "days": 1}).json()
    return got["version"], [e["title"] for e in got["days"][0]["events"]]


def version(client):  # noqa: F811
    return client.get("/api/calendar/version").json()["version"]


def test_a_change_in_google_shows_at_once_and_is_noticed_once(client, google):  # noqa: F811
    from app import gcal

    before, titles = day(client)
    assert titles == ["Lunch"] and version(client) == before
    assert not gcal.watch() and version(client) == before

    google.put("lunch", "Long lunch")
    assert day(client) == (before, ["Lunch"]), "kept for a while, until the change is noticed"
    assert gcal.watch()
    after, titles = day(client)
    assert titles == ["Long lunch"] and after != before
    # The same change isn't news the next time.
    assert not gcal.watch() and version(client) == after


def test_an_event_deleted_in_google_goes(client, google):  # noqa: F811
    from app import gcal

    before, _ = day(client)
    google.put("lunch", "Lunch", status="cancelled")
    assert gcal.watch()
    after, titles = day(client)
    assert titles == [] and after != before
    # Google goes on listing it. That isn't news, and the next one deleted is.
    assert not gcal.watch() and version(client) == after
    google.put("dinner", "Dinner", status="cancelled")
    gcal.watch()
    last = version(client)
    assert last != after
    gcal.watch()
    assert version(client) == last


def test_days_a_change_overtook_are_known_to_be_old_and_not_kept(client, google):  # noqa: F811
    from app import gcal

    def change():
        google.during = None
        google.put("lunch", "Long lunch")
        gcal.clear_cache()

    google.during = change
    old, titles = day(client)
    assert titles == ["Lunch"] and old != version(client)
    assert day(client) == (version(client), ["Long lunch"])


def test_a_calendar_that_cant_be_asked_is_left_as_it_was(client, google):  # noqa: F811
    from app import gcal

    before = version(client)
    google.refuse = "Drive API 503: Backend Error"
    assert not gcal.watch() and version(client) == before
    # Too long since the last change for Google to say: everything is read again, once.
    google.refuse = "Drive API 410: The requested minimum modification time lies too far in the past."
    assert gcal.watch() and version(client) != before
    google.refuse = None
    assert not gcal.watch()


def test_an_event_says_when_it_last_changed(client, google):  # noqa: F811
    listed = client.get("/api/calendar/days", params={"start": "2027-03-04", "days": 1}).json()["days"][0]["events"][0]
    opened = client.get("/api/calendar/event", params={"id": "lunch"}).json()
    assert listed["updated"] == opened["updated"] == google.held["lunch"]["updated"]
