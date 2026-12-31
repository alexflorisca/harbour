"""Invitations that come by email, read and answered. Google is the small calendar of test_calendar_events."""

import base64
from datetime import datetime
from email import message_from_bytes, policy

import pytest
from test_calendar_days import FakeResponse, client  # noqa: F401
from test_calendar_events import at, google  # noqa: F401

ME = "me@home.example"


def ics(*lines, method="REQUEST", uid="party@mail.example", start="DTSTART:20270123T123000Z", end="DTEND:20270123T133000Z",
        organiser="ORGANIZER;CN=Sam Reed:mailto:sam@work.example",
        me=f"ATTENDEE;ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=TRUE;CN={ME}:mailto:{ME}"):
    return "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", f"METHOD:{method}", "BEGIN:VEVENT", f"UID:{uid}", start, end, organiser, me,
                        "SUMMARY:Birthday party\\, at last", *lines, "END:VEVENT", "END:VCALENDAR", ""])


@pytest.fixture
def mail(google, monkeypatch):  # noqa: F811
    """The calendar, which can also be searched by an invitation's id, added to from one, and send email."""
    from app.importers import gdrive

    calendar, sent = gdrive.call, []
    google.sent, google.hidden = sent, set()

    def call(method, url, params=None, json=None, **kw):
        if "gmail" in url:
            sent.append(message_from_bytes(base64.urlsafe_b64decode(json["raw"]), policy=policy.default))
            return FakeResponse({"id": "m1"})
        if params and "iCalUID" in params:
            assert params["showHiddenInvitations"] == "true"
            return FakeResponse({"items": [e for e in google.held.values() if e.get("iCalUID") == params["iCalUID"]]})
        if url.endswith("/import"):
            google.held["added"] = {"id": "added", **json}
            return FakeResponse(google.held["added"])
        return calendar(method, url, params=params, json=json, **kw)

    monkeypatch.setattr(gdrive, "call", call)
    monkeypatch.setattr(gdrive, "email_of", lambda account=None: ME)
    return google


def look(client, text, account=""):  # noqa: F811
    r = client.post("/api/calendar/invitation", json={"calendar": text, "account": account})
    assert r.status_code == 200, r.text
    return r.json()


def answer(client, text, reply, status=204, **more):  # noqa: F811
    r = client.put("/api/calendar/invitation/answer", json={"calendar": text, "answer": reply, **more})
    assert r.status_code == status, r.text


def answers(event):
    return {a["email"]: a.get("responseStatus") for a in event["attendees"]}


def test_an_invitation_google_put_in_the_calendar_is_answered_there(client, mail):  # noqa: F811
    mail.held["invite"]["iCalUID"] = "party@mail.example"
    got = look(client, ics())
    assert (got["state"], got["event"]["id"], got["my_answer"], got["invited_by"]) == ("open", "invite", "none", "Sam Reed")
    # The calendar's time counts, not the one in the email.
    assert got["event"]["start"].startswith("2027-03-05T10:00") and got["moved"]

    answer(client, ics(), "yes", note="Bringing cake")
    assert answers(mail.held["invite"]) == {ME: "accepted", "sam@work.example": "accepted"}
    assert mail.calls[-1][2]["sendUpdates"] == "all"
    assert not mail.sent and "added" not in mail.held
    # Changing the answer keeps the note.
    answer(client, ics(), "maybe")
    got = look(client, ics())
    assert (got["my_answer"], got["my_note"]) == ("maybe", "Bringing cake")


def test_one_the_calendar_does_not_have_is_answered_by_email_and_added(client, mail):  # noqa: F811
    text = ics("DESCRIPTION:Bring a present.\\nCake at one with a very long line that is carried o\r\n n to the next", "SEQUENCE:2")
    got = look(client, text)
    assert (got["state"], got["event"]["id"], got["event"]["title"], got["my_answer"]) == ("open", "", "Birthday party, at last", "none")

    answer(client, text, "yes", note="See you there, all of us; " + "é" * 60)
    added = mail.held["added"]
    assert (added["iCalUID"], added["start"]["dateTime"], added["organizer"]["email"]) == (
        "party@mail.example", "2027-01-23T12:30:00+00:00", "sam@work.example")
    assert added["description"] == "Bring a present.\nCake at one with a very long line that is carried on to the next"
    assert answers(added)[ME] == "accepted"

    [message] = mail.sent
    assert (message["To"], message["Subject"]) == ("sam@work.example", "Accepted: Birthday party, at last")
    part = next(p for p in message.walk() if p.get_content_type() == "text/calendar")
    assert part.get_param("method") == "REPLY"
    reply = part.get_content()
    assert all(len(line.encode()) <= 75 for line in reply.splitlines())
    lines = reply.replace("\r\n", "\n").replace("\n ", "").splitlines()
    for line in ("METHOD:REPLY", "UID:party@mail.example", "SEQUENCE:2", f"ATTENDEE;PARTSTAT=ACCEPTED:mailto:{ME}",
                 "COMMENT:See you there\\, all of us\\; " + "é" * 60):
        assert line in lines
    # Once it's there, it is answered there.
    assert look(client, text)["my_answer"] == "yes"
    answer(client, text, "no")
    assert answers(mail.held["added"])[ME] == "declined" and len(mail.sent) == 1


def test_nothing_is_added_when_the_answer_could_not_be_sent(client, mail, monkeypatch):  # noqa: F811
    from app.importers import gdrive

    call = gdrive.call

    def refuse(method, url, **kw):
        if "gmail" in url:
            raise gdrive.DriveError("Drive API 403: Request had insufficient authentication scopes.")
        return call(method, url, **kw)

    monkeypatch.setattr(gdrive, "call", refuse)
    answer(client, ics(), "yes", status=403)
    assert "added" not in mail.held


@pytest.mark.parametrize("start, end, starts, zone", [
    ("DTSTART;TZID=GMT Standard Time:20270705T100000", "DTEND;TZID=GMT Standard Time:20270705T110000", "2027-07-05T10:00:00+01:00", "Europe/London"),
    ('DTSTART;TZID="/example.org/2020/America/New_York":20270705T100000', "DURATION:PT45M", "2027-07-05T10:00:00-04:00", "America/New_York"),
    ("DTSTART:20270705T100000", "DTEND:20270705T110000", "2027-07-05T10:00:00+01:00", "Europe/London"),
])
def test_times_are_read_however_the_sender_writes_zones(client, mail, start, end, starts, zone):  # noqa: F811
    text = ics("RRULE:FREQ=WEEKLY;COUNT=4", start=start, end=end)
    assert look(client, text)["event"]["repeats"]
    answer(client, text, "yes")
    added = mail.held["added"]
    assert added["start"] == {"dateTime": starts, "timeZone": zone} and added["recurrence"] == ["RRULE:FREQ=WEEKLY;COUNT=4"]
    assert datetime.fromisoformat(added["end"]["dateTime"]) > datetime.fromisoformat(starts)


def test_a_day_long_invitation(client, mail):  # noqa: F811
    got = look(client, ics(start="DTSTART;VALUE=DATE:20270123", end="DURATION:P2D"))
    assert (got["event"]["all_day"], got["event"]["start"], got["event"]["end"]) == (True, "2027-01-23", "2027-01-25")


def test_an_invitation_to_one_of_a_series_answers_only_that_one(client, mail):  # noqa: F811
    for e in mail.held.values():
        if e["id"].startswith("yoga"):
            e |= {"iCalUID": "yoga@mail.example", "organizer": {"email": "sam@work.example"},
                  "attendees": [{"email": ME, "self": True, "responseStatus": "needsAction"}]}
    one = ics("RECURRENCE-ID:20270316T180000Z", uid="yoga@mail.example")
    assert look(client, one)["event"]["id"] == "yoga_2027-03-16"
    answer(client, one, "no")
    assert {i for i, e in mail.held.items() if i.startswith("yoga") and answers(e)[ME] == "declined"} == {"yoga_2027-03-16"}
    # The whole series, when that is what the email is about.
    answer(client, ics(uid="yoga@mail.example"), "yes")
    assert answers(mail.held["yoga"])[ME] == "accepted"


def test_events_that_are_off_cannot_be_answered(client, mail):  # noqa: F811
    assert look(client, ics(method="CANCEL"))["state"] == "cancelled"
    mail.held["invite"] |= {"iCalUID": "party@mail.example", "status": "cancelled"}
    assert look(client, ics())["state"] == "gone"
    answer(client, ics(), "yes", status=404)
    assert "added" not in mail.held and not mail.sent


@pytest.mark.parametrize("text", [
    "not a calendar", ics(method="REPLY"), ics(method="PUBLISH"), ics(start="DTSTART:soon"), ics(start="DTSTART;TZID=Nowhere:20270705T100000"),
    ics(organiser=f"ORGANIZER:mailto:{ME}"),
])
def test_what_asks_nothing_shows_nothing(client, mail, text):  # noqa: F811
    assert look(client, text) is None


def test_an_account_whose_calendar_is_not_ticked_says_so(client, mail):  # noqa: F811
    assert look(client, ics(), account="other") == {"state": "off"}
    answer(client, ics(), "yes", status=404, account="other")
