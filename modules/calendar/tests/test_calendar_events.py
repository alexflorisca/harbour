"""One event opened, changed, moved, answered and deleted. Google is played by a small calendar that keeps what it is
sent, so these check what ends up in it."""

import copy
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from test_calendar_days import FakeResponse, client  # noqa: F401

LONDON = "Europe/London"


def at(day, time, zone=LONDON):
    return {"dateTime": datetime.fromisoformat(f"{day}T{time}").replace(tzinfo=ZoneInfo(zone)).isoformat(), "timeZone": zone}


def merge(old, new):
    """Google's PATCH: objects are merged, lists replaced, and null takes a field away."""
    for k, v in new.items():
        if v is None:
            old.pop(k, None)
        elif isinstance(v, dict):
            old[k] = merge(dict(old.get(k) or {}), v)
        else:
            old[k] = v
    return old


@pytest.fixture
def google(monkeypatch):
    from app import gcal, tenant
    from app.importers import gdrive
    from app.modules.calendar.backend import calendar

    me = {"email": "me@home.example", "self": True, "responseStatus": "accepted"}
    mine = {"email": "me@home.example", "self": True}
    weekly = [{"id": f"yoga_{d}", "summary": "Yoga", "recurringEventId": "yoga", "organizer": mine,
               "start": at(d, "18:00"), "end": at(d, "19:00"), "originalStartTime": at(d, "18:00")}
              for d in ("2027-03-02", "2027-03-09", "2027-03-16", "2027-03-23", "2027-03-30")]
    held = {e["id"]: e for e in [
        {"id": "lunch", "summary": "Lunch", "organizer": mine, "start": at("2027-03-04", "12:30"), "end": at("2027-03-04", "13:30"),
         "location": "Harbour Cafe", "attendees": [me, {"email": "sam@work.example", "displayName": "Sam Reed", "responseStatus": "accepted"},
                                                   {"email": "ana@work.example"},
                                                   {"email": "room@work.example", "displayName": "Room 4", "resource": True}],
         "attachments": [{"title": "Menu", "fileUrl": "https://drive.google.com/file/d/1/view"}, {"title": "Bad", "fileUrl": "javascript:alert(1)"}],
         "description": "Bring <b>ideas</b><br><a href=\"https://example.com/plan\">the plan</a><script>alert(1)</script>"},
        {"id": "invite", "summary": "Review", "organizer": {"email": "sam@work.example", "displayName": "Sam Reed"},
         "start": at("2027-03-05", "10:00"), "end": at("2027-03-05", "11:00"),
         "attendees": [{**me, "responseStatus": "needsAction"}, {"email": "sam@work.example", "responseStatus": "accepted"}]},
        {"id": "trip", "summary": "Lisbon", "start": {"date": "2027-03-10"}, "end": {"date": "2027-03-13"}},
        {"id": "yoga", "summary": "Yoga", "organizer": mine, "start": at("2027-03-02", "18:00"), "end": at("2027-03-02", "19:00"),
         "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=TU"], "location": "Studio"},
        *weekly,
    ]}
    google = type("Google", (), {"held": held, "weekly": weekly, "calls": [], "broken": None})()

    def call(method, url, params=None, json=None, **kw):
        params = params or {}
        google.calls.append((method, url.split("/calendar/v3")[1], params))
        if google.broken and google.broken(method, url):
            raise gdrive.DriveError("Drive API 503: Backend Error")
        if url.endswith("/calendars/primary"):
            raise gdrive.DriveError("Drive API 403: Request had insufficient authentication scopes.")
        key = url.split("/events", 1)[1].strip("/")
        if key.endswith("/instances"):
            return FakeResponse({"items": copy.deepcopy(weekly)})
        if method == "POST":
            made = merge({"id": f"new{len(held)}", "organizer": mine}, copy.deepcopy(json))
            held[made["id"]] = made
            return FakeResponse(copy.deepcopy(made))
        if not key:
            return FakeResponse({"timeZone": LONDON, "items": copy.deepcopy([e for e in held.values() if e["id"] != "yoga"])})
        if key not in held:
            raise gdrive.DriveError("Drive API 404: Not Found")
        if method == "DELETE":
            del held[key]
            return FakeResponse(None)
        if method == "PATCH":
            merge(held[key], copy.deepcopy(json))
        return FakeResponse(copy.deepcopy(held[key]))

    monkeypatch.setattr(gdrive, "call", call)
    monkeypatch.setattr(gcal, "accounts", lambda: [gdrive.MAIN])
    calendar.changed()
    tenant.state("calendar_zones", dict).clear()
    yield google
    calendar.changed()


def change(client, event_id, status=200, **body):  # noqa: F811
    r = client.patch("/api/calendar/event", params={"id": event_id}, json=body)
    assert r.status_code == status, r.text
    return r.json()


def when(e):
    return [datetime.fromisoformat(e[k]["dateTime"]).strftime("%Y-%m-%d %H:%M") for k in ("start", "end")]


# ---------- opened ----------


def test_an_event_opens_with_everything_it_says(client, google):  # noqa: F811
    got = client.get("/api/calendar/event", params={"id": "lunch"}).json()
    assert (got["title"], got["location"], got["editable"], got["repeats"], got["guests"]) == ("Lunch", "Harbour Cafe", True, False, 2)
    assert got["people"] == [{"name": "Sam Reed", "email": "sam@work.example", "answer": "yes"},
                             {"name": "ana", "email": "ana@work.example", "answer": None}]
    assert got["files"] == [{"title": "Menu", "link": "https://drive.google.com/file/d/1/view"}]
    assert got["notes"] == [{"text": "Bring ideas\n"}, {"text": "the plan", "href": "https://example.com/plan"}]
    assert got["my_answer"] is None and got["note"] is None
    assert got["related"]["mail"] == {"addresses": ["sam@work.example", "ana@work.example"], "between": 1}

    invited = client.get("/api/calendar/event", params={"id": "invite"}).json()
    assert (invited["invited_by"], invited["my_answer"], invited["editable"]) == ("Sam Reed", "none", False)
    assert client.get("/api/calendar/event", params={"id": "nope"}).status_code == 404
    # An account that isn't ticked is never asked.
    assert client.get("/api/calendar/event", params={"id": "lunch", "account": "other"}).status_code == 404


def test_an_event_still_opens_when_what_goes_with_it_cant_be_found(client, google, monkeypatch):  # noqa: F811
    from app import related

    monkeypatch.setattr(related, "with_event", lambda *a: 1 / 0)
    got = client.get("/api/calendar/event", params={"id": "lunch"}).json()
    assert (got["title"], got["related"]) == ("Lunch", None)


def test_who_is_invited_is_kept_with_the_events_read_for_search(client, google):  # noqa: F811
    from app import gcal
    from app.db import connect

    google.held["lunch"]["attendees"][2]["responseStatus"] = "declined"
    gcal.sync()
    with connect() as c:
        guests = dict(c.execute("SELECT id, guests FROM calendar_events").fetchall())
    assert guests["lunch"] == "sam@work.example" and guests["trip"] == ""


def test_an_event_on_show_opens_without_asking_google_again(client, google):  # noqa: F811
    client.get("/api/calendar/days", params={"start": "2027-03-01", "days": 7})
    asked = len(google.calls)
    assert client.get("/api/calendar/event", params={"id": "lunch"}).json()["title"] == "Lunch"
    assert len(google.calls) == asked


def test_a_meeting_note_is_found_from_its_event_after_it_moves(client, google):  # noqa: F811
    from app import meetings

    note = meetings.start(event=client.get("/api/calendar/event", params={"id": "lunch"}).json())
    change(client, "lunch", day="2027-03-05", at="12:00", minutes=60)
    assert client.get("/api/calendar/event", params={"id": "lunch"}).json()["note"] == {"id": note, "title": "Lunch"}


@pytest.mark.parametrize("description, shown", [
    ("Line one\nLine two", "Line one\nLine two"),
    ("<p>One</p><p>Two</p><ul><li>a</li><li>b</li></ul>", "One\nTwo\n• a\n• b"),
    ("<b>To bring</b><ul><li>Costs</li></ul>Draft: <br><br>x", "To bring\n• Costs\nDraft:\n\nx"),
    ("Agenda\n\n-::~:~::~:~:~:~::~:~::-\nJoin with Google Meet: https://meet.google.com/x\n-::~:~::~:~:~:~::~:~::-", "Agenda"),
    ("Hi\n________________\n\n\n\nBye", "Hi\n\nBye"),
    ("1 < 2 &amp; so on", "1 < 2 & so on"),
    ("", ""),
])
def test_notes_read_as_plain_text(description, shown):
    from app.modules.calendar.backend.event import notes

    assert "".join(p["text"] for p in notes(description)) == shown


def test_links_in_notes_are_only_to_web_pages():
    from app.modules.calendar.backend.event import notes

    found = notes('See (https://example.com/a). <a href="javascript:alert(1)">tap</a> <a href="https://b.example">b</a>')
    assert [p["href"] for p in found if "href" in p] == ["https://example.com/a", "https://b.example"]
    assert "".join(p["text"] for p in found) == "See (https://example.com/a). tap b"


# ---------- added ----------


def test_an_event_is_added_with_everything_asked_for(client, google):  # noqa: F811
    r = client.post("/api/calendar/events", json={
        "title": "Call", "day": "2027-03-08", "at": "09:00", "minutes": 45, "zone": "America/New_York", "location": "Phone",
        "guests": ["sam@work.example"], "repeat": "fortnightly", "until": "2027-05-01", "meet": True, "tell": True})
    assert r.status_code == 201, r.text
    made = google.held[r.json()["id"]]
    assert when(made) == ["2027-03-08 09:00", "2027-03-08 09:45"] and made["start"]["timeZone"] == "America/New_York"
    assert made["recurrence"] == ["RRULE:FREQ=WEEKLY;INTERVAL=2;UNTIL=20270502T035959Z"]
    assert made["attendees"] == [{"email": "sam@work.example"}] and "createRequest" in made["conferenceData"]
    assert google.calls[-1][2]["sendUpdates"] == "all"

    trip = client.post("/api/calendar/events", json={"title": "Trip", "day": "2027-03-08", "last": "2027-03-10"}).json()
    assert (trip["start"], trip["end"]) == ("2027-03-08", "2027-03-11")
    for bad in ({"last": "2027-03-01"}, {"guests": ["sam"]}, {"title": "  "}):
        assert client.post("/api/calendar/events", json={"title": "x", "day": "2027-03-08", **bad}).status_code == 422


def test_an_event_made_from_an_email_links_back_to_it(client, google):  # noqa: F811
    source = {"title": "Yoga on Tuesdays?", "link": "https://mail.google.com/mail/u/0/#all/18c1f0a2b3c4d5e6"}
    made = client.post("/api/calendar/events", json={"title": "Yoga", "day": "2027-04-06", "at": "18:00", "repeat": "weekly",
                                                     "source": source}).json()
    # Kept where guests can't see it, and through a change.
    assert "description" not in google.held[made["id"]] and "source" not in google.held[made["id"]]
    change(client, made["id"], title="Yoga with Sam", scope="all")
    assert client.get("/api/calendar/event", params={"id": made["id"]}).json()["source"] == source
    assert client.get("/api/calendar/event", params={"id": "lunch"}).json()["source"] is None
    # A series split in two keeps it in both.
    google.held["yoga"]["extendedProperties"] = google.held[made["id"]]["extendedProperties"]
    later = change(client, "yoga_2027-03-16", title="Pilates", scope="following")
    assert client.get("/api/calendar/event", params={"id": later["id"]}).json()["source"] == source
    # Anything else that says it is one, in Google or sent here, is no link to follow.
    google.held["lunch"]["extendedProperties"] = {"private": {"harbour_source_link": "javascript:alert(1)"}}
    client.patch("/api/calendar/event", params={"id": "lunch"}, json={"title": "Lunch!"})
    assert client.get("/api/calendar/event", params={"id": "lunch"}).json()["source"] is None
    bad = {"title": "x", "day": "2027-04-06", "source": {"title": "", "link": "//evil.example"}}
    assert client.post("/api/calendar/events", json=bad).status_code == 422


# ---------- changed ----------


def test_only_what_was_changed_is_sent(client, google):  # noqa: F811
    before = copy.deepcopy(google.held["lunch"])
    change(client, "lunch", title="Long lunch")
    assert google.held["lunch"] == {**before, "summary": "Long lunch"}
    assert google.calls[-1][2]["sendUpdates"] == "none"


def test_an_event_moves_and_the_days_show_it_at_once(client, google):  # noqa: F811
    client.get("/api/calendar/days", params={"start": "2027-03-01", "days": 7})
    change(client, "lunch", day="2027-03-06", at="14:00", minutes=90, tell=True)
    assert when(google.held["lunch"]) == ["2027-03-06 14:00", "2027-03-06 15:30"]
    assert google.calls[-1][2]["sendUpdates"] == "all"
    days = {d["day"]: [e["title"] for e in d["events"]]
            for d in client.get("/api/calendar/days", params={"start": "2027-03-01", "days": 7}).json()["days"]}
    assert "Lunch" in days["2027-03-06"] and "Lunch" not in days["2027-03-04"]


def test_a_time_is_the_devices_and_the_event_keeps_its_zone(client, google):  # noqa: F811
    change(client, "lunch", day="2027-03-04", at="09:00", minutes=60, zone="America/New_York")
    assert when(google.held["lunch"])[0] == "2027-03-04 14:00" and google.held["lunch"]["start"]["timeZone"] == LONDON


def test_an_event_can_become_all_day_and_back(client, google):  # noqa: F811
    change(client, "lunch", day="2027-03-04", at=None, last="2027-03-05")
    assert google.held["lunch"]["start"] == {"date": "2027-03-04"} and google.held["lunch"]["end"] == {"date": "2027-03-06"}
    change(client, "trip", day="2027-03-10", at="08:00", minutes=30)
    assert when(google.held["trip"])[0] == "2027-03-10 08:00" and "date" not in google.held["trip"]["start"]


def test_guests_who_stay_keep_their_answers(client, google):  # noqa: F811
    change(client, "lunch", guests=["Sam@work.example", "lee@work.example"])
    assert [(a["email"], a.get("responseStatus")) for a in google.held["lunch"]["attendees"]] == [
        ("me@home.example", "accepted"), ("sam@work.example", "accepted"), ("room@work.example", None), ("lee@work.example", None)]


def test_a_guest_added_elsewhere_meanwhile_stays_invited(client, google):  # noqa: F811
    google.held["lunch"]["attendees"].append({"email": "new@work.example"})
    change(client, "lunch", guests=["sam@work.example", "lee@work.example"], guests_were=["Sam@work.example", "ana@work.example"])
    assert [a["email"] for a in google.held["lunch"]["attendees"]] == [
        "me@home.example", "sam@work.example", "room@work.example", "new@work.example", "lee@work.example"]


def test_a_guest_list_google_sends_only_part_of_is_left_alone(client, google):  # noqa: F811
    google.held["lunch"]["attendeesOmitted"] = True
    before = copy.deepcopy(google.held["lunch"])
    assert "too many guests" in change(client, "lunch", 400, guests=["sam@work.example"], guests_were=[])["detail"]
    assert google.held["lunch"] == before


def test_someone_elses_event_is_theirs_to_change(client, google):  # noqa: F811
    before = copy.deepcopy(google.held["invite"])
    assert "set this event up" in change(client, "invite", 400, title="Mine now")["detail"]
    assert google.held["invite"] == before


# ---------- repeating ----------


def test_one_of_a_series_changes_alone(client, google):  # noqa: F811
    series = copy.deepcopy(google.held["yoga"])
    change(client, "yoga_2027-03-16", day="2027-03-17", at="19:00", minutes=60)
    assert when(google.held["yoga_2027-03-16"])[0] == "2027-03-17 19:00" and google.held["yoga"] == series
    change(client, "yoga_2027-03-16", 400, repeat="daily")


def test_a_whole_series_moves_by_as_much_as_one_was_moved(client, google):  # noqa: F811
    change(client, "yoga_2027-03-16", day="2027-03-18", at="07:30", minutes=45, scope="all")
    yoga = google.held["yoga"]
    assert when(yoga) == ["2027-03-04 07:30", "2027-03-04 08:15"] and yoga["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=TH"]


def test_this_and_later_ones_become_a_series_of_their_own(client, google):  # noqa: F811
    google.held["yoga"]["recurrence"] = ["RRULE:FREQ=WEEKLY;COUNT=5"]
    made = change(client, "yoga_2027-03-16", title="Pilates", scope="following")
    # 16 March is still before the clocks change, so 18:00 in London is 18:00 UTC.
    assert google.held["yoga"]["recurrence"] == ["RRULE:FREQ=WEEKLY;UNTIL=20270316T175959Z"]
    new = google.held[made["id"]]
    assert (new["summary"], new["location"], new["recurrence"]) == ("Pilates", "Studio", ["RRULE:FREQ=WEEKLY;COUNT=3"])
    assert when(new) == ["2027-03-16 18:00", "2027-03-16 19:00"]


def test_a_series_is_left_as_it_was_when_google_stops_halfway(client, google):  # noqa: F811
    before = copy.deepcopy(google.held)
    google.broken = lambda method, url: method == "PATCH"
    change(client, "yoga_2027-03-16", 502, title="Pilates", scope="following")
    assert google.held == before


def test_later_ones_survive_an_answer_from_google_that_got_lost(client, google):  # noqa: F811
    """The series is ended, but Google's answer never came: the new one mustn't be taken back."""
    from app.importers import gdrive

    real = gdrive.call

    def lost(method, url, **kw):
        done = real(method, url, **kw)
        if method == "PATCH":
            raise gdrive.DriveError("Drive API 503: Backend Error")
        return done

    with pytest.MonkeyPatch.context() as m:
        m.setattr(gdrive, "call", lost)
        made = change(client, "yoga_2027-03-16", title="Pilates", scope="following")
    assert google.held[made["id"]]["summary"] == "Pilates" and "UNTIL" in google.held["yoga"]["recurrence"][0]


def test_just_this_one_of_a_series_opened_from_search_is_never_the_series(client, google):  # noqa: F811
    change(client, "yoga", title="Pilates")
    assert google.held["yoga"]["summary"] == "Yoga" and google.held["yoga_2027-03-02"]["summary"] == "Pilates"
    client.delete("/api/calendar/event", params={"id": "yoga"})
    assert "yoga" in google.held and "yoga_2027-03-02" not in google.held
    # With its first time gone, there is no telling which one is meant.
    google.weekly[0]["status"] = "cancelled"
    assert client.delete("/api/calendar/event", params={"id": "yoga"}).status_code == 400 and "yoga" in google.held
    change(client, "yoga", title="Stretching", scope="all", day="2027-03-03", at="18:00")
    assert google.held["yoga"]["summary"] == "Stretching" and google.held["yoga"]["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=WE"]


def test_from_the_first_on_is_the_whole_series(client, google):  # noqa: F811
    change(client, "yoga_2027-03-02", title="Pilates", scope="following")
    assert google.held["yoga"]["summary"] == "Pilates"


def test_a_series_can_stop_repeating_and_an_event_start(client, google):  # noqa: F811
    made = change(client, "yoga_2027-03-16", repeat="never", scope="following")
    assert "recurrence" not in google.held[made["id"]] and "UNTIL" in google.held["yoga"]["recurrence"][0]
    change(client, "lunch", repeat="weekly")
    assert google.held["lunch"]["recurrence"] == ["RRULE:FREQ=WEEKLY"]
    assert client.get("/api/calendar/event/repeat", params={"id": "lunch"}).json() == {"repeat": "weekly", "until": None}


@pytest.mark.parametrize("rule, start, read", [
    ("FREQ=WEEKLY;BYDAY=TU;WKST=SU", "2027-03-02", ("weekly", None)),
    ("FREQ=WEEKLY;BYDAY=FR,MO,TU,WE,TH", "2027-03-02", ("weekdays", None)),
    ("FREQ=MONTHLY;BYMONTHDAY=2;UNTIL=20270630", "2027-03-02", ("monthly", "2027-06-30")),
    ("FREQ=WEEKLY;BYDAY=TU,TH", "2027-03-02", ("custom", None)),
    ("FREQ=DAILY;COUNT=4", "2027-03-02", ("custom", None)),
    # The last moment of 31 July in London, an hour before it is in UTC.
    ("FREQ=YEARLY;UNTIL=20270731T225959Z", "2027-03-02", ("yearly", "2027-07-31")),
])
def test_rules_are_read_as_the_choices_offered(rule, start, read):
    from app.modules.calendar.backend import repeats

    got = repeats.read([f"RRULE:{rule}"], date.fromisoformat(start), ZoneInfo(LONDON))
    assert (got["repeat"], got["until"]) == read


@pytest.mark.parametrize("rule, new, moved", [
    ("FREQ=WEEKLY;BYDAY=TU,TH", "2027-03-05", "FREQ=WEEKLY;BYDAY=FR,SU"),
    ("FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "2027-03-03", "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"),
    ("FREQ=MONTHLY;BYDAY=1TU", "2027-03-10", "FREQ=MONTHLY;BYDAY=2WE"),
    ("FREQ=MONTHLY;BYMONTHDAY=2", "2027-03-10", "FREQ=MONTHLY;BYMONTHDAY=10"),
    ("FREQ=MONTHLY;BYMONTHDAY=2,16", "2027-03-10", None),
])
def test_a_rule_moves_with_its_event(rule, new, moved):
    from app.modules.calendar.backend import repeats

    old = date(2027, 3, 2)
    if moved is None:
        with pytest.raises(repeats.CantShift):
            repeats.shifted([f"RRULE:{rule}"], old, date.fromisoformat(new))
    else:
        assert repeats.shifted([f"RRULE:{rule}"], old, date.fromisoformat(new)) == [f"RRULE:{moved}"]


# ---------- answered and deleted ----------


def test_an_invitation_is_answered_and_its_sender_told(client, google):  # noqa: F811
    assert client.put("/api/calendar/event/answer", params={"id": "invite"}, json={"answer": "maybe"}).status_code == 204
    assert [a["responseStatus"] for a in google.held["invite"]["attendees"]] == ["tentative", "accepted"]
    assert google.calls[-1][2]["sendUpdates"] == "all"
    assert client.put("/api/calendar/event/answer", params={"id": "trip"}, json={"answer": "yes"}).status_code == 400


@pytest.mark.parametrize("scope, left", [("this", "yoga"), ("following", "yoga"), ("all", None)])
def test_deleting_takes_as_much_of_a_series_as_was_asked(client, google, scope, left):  # noqa: F811
    r = client.delete("/api/calendar/event", params={"id": "yoga_2027-03-16", "scope": scope})
    assert r.status_code == 204
    assert ("yoga" in google.held) == (left is not None)
    if scope == "this":
        assert "yoga_2027-03-16" not in google.held and "UNTIL" not in google.held["yoga"]["recurrence"][0]
    if scope == "following":
        assert google.held["yoga"]["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=TU;UNTIL=20270316T175959Z"]


def test_a_deleted_event_is_gone_from_search_too(client, google):  # noqa: F811
    from app import gcal, records

    gcal.sync()
    assert records.find("lisbon")[0]["link"] == "/calendar?event=trip"
    client.delete("/api/calendar/event", params={"id": "trip"})
    assert not [r for r in records.find("lisbon") if r["kind"] == "event"]
    assert client.delete("/api/calendar/event", params={"id": "trip"}).status_code == 404


def test_an_event_answered_no_is_left_out_until_the_answer_changes(client, google):  # noqa: F811
    from app import gcal, records

    def seen():
        days = client.get("/api/calendar/days", params={"start": "2027-03-01", "days": 7}).json()["days"]
        gcal.clear_cache()
        gcal.sync()
        return ("Review" in [e["title"] for d in days for e in d["events"]],
                "Review" in [e["title"] for e in gcal.events_between(date(2027, 3, 1), date(2027, 3, 8))],
                bool([r for r in records.find("review") if r["kind"] == "event"]))

    def say(answer):
        assert client.put("/api/calendar/event/answer", params={"id": "invite"}, json={"answer": answer}).status_code == 204

    assert seen() == (True, True, True)
    say("no")
    assert seen() == (False, False, False)
    # It still opens, as from its invitation, so the answer can change.
    assert client.get("/api/calendar/event", params={"id": "invite"}).json()["my_answer"] == "no"
    say("maybe")
    assert seen() == (True, True, True)
