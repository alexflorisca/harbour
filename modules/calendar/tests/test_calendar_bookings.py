"""A booking found in an email, opened as an event with the emails about it."""

from datetime import date, datetime, timedelta

import pytest
from test_calendar_days import client  # noqa: F401

TODAY = date.today()
DAY = TODAY + timedelta(days=9)
CLINIC = "Northwind Clinic <hello@northwind.example>"


def email(subject: str, text: str, sender: str = CLINIC, thread: str | None = None, sent: date = TODAY) -> str:
    """An email as it is after indexing. Returns its conversation."""
    from app import email_dates, items
    from app.db import new_id, transaction

    name, address = sender.rstrip(">").split(" <")
    with transaction() as c:
        item = items.create_item(c, kind="document", title=subject, source="gmail")
        c.execute("UPDATE items SET extracted_text = packtext(?) WHERE id = ?", (text, item))
        message = new_id()
        c.execute("INSERT INTO gmail_messages (id, thread_id, item_id, sender, sent_at) VALUES (?, ?, ?, ?, ?)",
                  (message, thread or message, item, name, f"{sent}T09:00:00+00:00"))
        c.execute("INSERT INTO gmail_addresses (message_id, role, address, name) VALUES (?, 'from', ?, ?)", (message, address, name))
        email_dates.remember(c, item, subject, text, sent, sender)
    return thread or message


def said(d: date) -> str:
    return f"{d:%A} {d.day} {d:%B %Y}"


@pytest.fixture
def booked(client):  # noqa: F811
    own = email("Appointment confirmation", f"This is a confirmation of your appointment.\nDate & Time: {said(DAY)} at 3:00pm")
    events = client.get("/api/calendar/days", params={"start": DAY.isoformat(), "days": 1}).json()["days"][0]["events"]
    assert len(events) == 1
    return own, events[0]


def opened(client, e):  # noqa: F811
    r = client.get("/api/calendar/event", params={"id": e["id"]})
    assert r.status_code == 200, r.text
    return r.json()


def threads(event) -> list[str]:
    return [e["link"].rsplit("/", 1)[1] for e in event["related"]["emails"]]


def test_it_opens_with_its_time_and_every_email_about_it(client, booked):  # noqa: F811
    own, e = booked
    reminder = email("See you soon", f"A reminder of your appointment on {said(DAY)}.", sent=TODAY + timedelta(days=1))
    email("Re: See you soon", f"Still on for {said(DAY)}?", thread=reminder, sent=TODAY + timedelta(days=2))
    email("Our winter hours", "We are closed at the end of the month.")
    email("Dinner", f"Shall we eat on {said(DAY)}?", sender="Kim Roe <kim@home.example>")
    got = opened(client, e)
    assert (got["title"], got["start"], got["all_day"]) == (e["title"], e["start"], False)
    # The one it was found in first, a conversation once, and nothing about another day or from anyone else.
    assert threads(got) == [own, reminder]
    assert got["related"]["emails"][0]["title"] == "Appointment confirmation"
    assert not got.get("editable") and got["my_answer"] is None and got["source"] is None


def test_an_email_said_not_to_belong_stays_away(client, booked):  # noqa: F811
    own, e = booked
    other = email("See you soon", f"A reminder of your appointment on {said(DAY)}.")
    assert threads(opened(client, e)) == [own, other]
    from app import unrelated

    unrelated.say(f"event:{e['id']}", f"mail:{other}")
    assert threads(opened(client, e)) == [own]


def test_its_reference_is_kept_and_not_its_time(client):  # noqa: F811
    from app.db import connect, now

    note = client.post("/api/items", json={"title": "Trip plan", "body_html": "<p>Booked</p>"}).json()
    with connect() as c:
        c.execute("INSERT INTO reminders (id, item_id, due, text, source, created_at) VALUES ('r1', ?, ?, ?, 'auto', ?)",
                  (note["id"], DAY.isoformat(), "Train: Trip to York · 08:25 · ref XK7Q2P", now()))
    got = opened(client, {"id": "reminder:r1"})
    assert got["notes"] == [{"text": "Reference XK7Q2P"}]
    # Found in a note, which it leads back to.
    assert got["source"] == {"title": "Trip plan", "link": f"/?item={note['id']}"}


def test_one_that_is_gone_says_so(client, booked):  # noqa: F811
    _, e = booked
    assert client.delete(f"/api/reminders/{e['reminder_id']}").status_code == 204
    assert client.get("/api/calendar/event", params={"id": e["id"]}).status_code == 404


def test_what_the_same_place_says_about_other_appointments_is_left_out(client, booked, monkeypatch):  # noqa: F811
    from app import related

    own, e = booked
    other = email("Appointment confirmation", f"Your appointment is on {said(DAY + timedelta(days=7))} at 3:00pm")
    wrong = {"title": "Appointment confirmation", "from": "Northwind Clinic", "at": f"{TODAY}T09:00:00+00:00",
             "link": f"https://mail.google.com/mail/#all/{other}"}
    # As an event's are found, by the words of its title.
    monkeypatch.setattr(related, "with_event", lambda *a: {"named": [], "tasks": [], "notes": [], "mail": None, "organisations": [],
                                                           "emails": [wrong], "files": [{**wrong, "title": "Form.pdf"}]})
    got = opened(client, e)
    assert threads(got) == [own] and got["related"]["files"] == []


def test_it_never_leaves_the_day_when_it_is_added_to_google(client, booked, monkeypatch):  # noqa: F811
    """Google's own event takes its place at once, and it stays when Google can't be read."""
    from app import gcal
    from app.importers import gdrive

    held: list[dict] = []
    down = False

    class Reply:
        def __init__(self, data):
            self.data = data

        def json(self):
            return self.data

    def call(method, url, **kw):
        if down:
            raise gdrive.DriveError("Drive API 503: Backend Error")
        if method == "POST":
            # As Google sends it back, with the hour's own offset.
            times = {end: {"dateTime": datetime.fromisoformat(kw["json"][end]["dateTime"]).astimezone().isoformat()}
                     for end in ("start", "end")}
            held.append({"id": "g1", "summary": kw["json"]["summary"], "htmlLink": "https://calendar.google.com/g1", **times})
            return Reply(held[0])
        return Reply({"timeZone": "Europe/London", "items": held})

    monkeypatch.setattr(gdrive, "call", call)
    monkeypatch.setattr(gcal, "accounts", lambda: [gdrive.MAIN])
    gcal.clear_cache()

    def on_the_day():
        r = client.get("/api/calendar/days", params={"start": DAY.isoformat(), "days": 1})
        return [e["id"] for e in r.json()["days"][0]["events"]]

    own = booked[1]
    assert on_the_day() == [own["id"]]
    assert client.post(f"/api/reminders/{own['reminder_id']}/calendar").status_code == 200
    assert on_the_day() == ["g1"]

    down = True
    gcal.clear_cache()
    assert on_the_day() == ["g1"]
    # Nor when Harbour has started since, with nothing kept.
    gcal._last.clear()
    assert on_the_day() == [own["id"]]

    # Deleted in Google, it stays away.
    down = False
    held.clear()
    gcal.clear_cache()
    assert on_the_day() == []
