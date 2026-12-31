"""Emails that come back: ones nobody answered, and ones kept until a day."""

import base64
from datetime import UTC, datetime, timedelta
from email import message_from_bytes

import pytest
from test_mail_drafts import later as send_waiting
from test_mail_drafts import new
from test_mail_inbox import client, drain, gmail, ids, install, page  # noqa: F401

from app.mailboxes import gmail as gmailbox

SOON = (datetime.now(UTC) + timedelta(days=3)).isoformat(timespec="seconds")


@pytest.fixture
def sends(gmail, monkeypatch):  # noqa: F811
    """Gmail keeping what is sent through it, as it does."""
    plain = gmail.post

    def post(path, body):
        if path != "/messages/send":
            return plain(path, body)
        gmail.sent.append(body)
        mid = f"s{len(gmail.sent)}"
        raw = message_from_bytes(base64.urlsafe_b64decode(body["raw"]))
        gmail.add(mid, raw["Subject"], sender="me@example.com", labels=("SENT",), thread=body.get("threadId"))
        gmail.messages[mid]["payload"]["headers"][2]["value"] = raw["To"]
        return {"id": mid, "threadId": gmail.messages[mid]["threadId"]}

    monkeypatch.setattr(gmail, "post", post)

    monkeypatch.setattr(gmailbox, "_post", post)
    return gmail


def day_comes(table="mail_nudges", column="at"):
    """The day picked arrives, and the minute's work is done."""
    from app import modules
    from app.db import transaction

    with transaction() as c:
        c.execute(f"UPDATE {table} SET {column} = ?", ((datetime.now(UTC) - timedelta(minutes=1)).isoformat(timespec="seconds"),))
    modules.tick()
    drain()


def refresh():
    from app.modules.mail.backend import inbox

    inbox.refresh_job()


def nudges(client):  # noqa: F811
    return [(n["id"], n["due"]) for n in client.get("/api/mail").json()["nudges"]]


def ask(client, at=SOON):  # noqa: F811
    d = new(client, subject="Rent", nudge_at=at)
    assert d["nudge_at"] and client.post(f"/api/mail/drafts/{d['id']}/send").status_code == 200
    send_waiting()


def test_an_email_nobody_answers_comes_back(sends, client):  # noqa: F811
    ask(client)
    [n] = client.get("/api/mail").json()["nudges"]
    assert (n["id"], n["to"], n["subject"], n["at"], n["due"]) == ("as1", "Ola", "Rent", SOON, False)

    day_comes()
    assert nudges(client) == [("as1", True)]
    assert client.get("/api/mail/threads/as1").json()["nudge"]["due"]

    # Put away, and back with Undo.
    url = "/api/mail/threads/as1/nudge"
    assert client.put(url, json={"at": None}).status_code == 204 and nudges(client) == []
    client.post(url + "/restore")
    assert nudges(client) == [("as1", True)]
    # Put off, it waits again.
    client.put(url, json={"at": SOON})
    assert nudges(client) == [("as1", False)]
    day_comes()

    # Writing again is dealing with it.
    client.post("/api/mail/threads/as1/reply", json={"text": "Any news?"})
    assert nudges(client) == []


def test_an_answer_takes_the_reminder_away(sends, client):  # noqa: F811
    ask(client)
    sends.add("r1", "Re: Rent", sender="Ola <ola@uni.edu>", thread="as1", days_ago=-0.001)
    refresh()
    assert nudges(client) == []


def test_an_answer_outside_the_inbox_counts(sends, client):  # noqa: F811
    ask(client)
    sends.add("r1", "Re: Rent", sender="Ola <ola@uni.edu>", thread="as1", labels=(), days_ago=-0.001)
    refresh()
    assert nudges(client) == [("as1", False)]
    day_comes()
    assert nudges(client) == []


def test_an_out_of_office_reply_is_not_an_answer(sends, client):  # noqa: F811
    ask(client)
    sends.add("r1", "Automatic reply: Rent", sender="Ola <ola@uni.edu>", thread="as1", headers={"Auto-Submitted": "auto-replied"},
              days_ago=-0.001)
    refresh()
    assert nudges(client) == [("as1", False)]
    day_comes()
    assert nudges(client) == [("as1", True)]


def test_a_deleted_email_is_forgotten(sends, client):  # noqa: F811
    ask(client)
    sends.messages["s1"]["labelIds"] = ["TRASH"]
    day_comes()
    assert nudges(client) == []


def test_it_waits_when_gmail_cannot_be_asked(sends, client, monkeypatch):  # noqa: F811
    from app.importers import gdrive

    def down(*_, **__):
        raise gdrive.DriveError("Drive API 503: later")

    ask(client)
    with monkeypatch.context() as m:
        m.setattr(gmailbox, "_get", down)
        day_comes()
        assert nudges(client) == [("as1", False)]
    day_comes()
    assert nudges(client) == [("as1", True)]


def test_a_reply_with_a_reminder(sends, client):  # noqa: F811
    sends.add("q1", "Boiler", labels=("INBOX",))
    page(client)
    assert client.put("/api/mail/threads/aq1/nudge", json={"at": SOON}).status_code == 422
    client.post("/api/mail/threads/aq1/reply", json={"text": "When can you come?", "nudge_at": SOON})
    # A second thought sent after it doesn't lose the reminder.
    client.post("/api/mail/threads/aq1/reply", json={"text": "Any day is fine."})
    assert nudges(client) == [("aq1", False)]
    day_comes()
    v = page(client)
    # It shows once, and isn't offered for archiving.
    assert nudges(client) == [("aq1", True)]
    assert not v["important"] + v["new"] + v["paper"] and v["dealt_with"]["threads"] == 0

    # An email sent without one can be given one afterwards.
    client.put("/api/mail/threads/aq1/nudge", json={"at": None})
    assert client.put("/api/mail/threads/aq1/nudge", json={"at": SOON}).status_code == 204
    [n] = client.get("/api/mail").json()["nudges"]
    assert n["to"] == "Sam Lee" and not n["due"]


def test_reply_later_until_a_day(gmail, client):  # noqa: F811
    from app.db import kv_get

    gmail.add("c1", "Dinner?")
    page(client)
    url = "/api/mail/threads/ac1/later"
    assert client.put(url, json={"until": "2027-01-04T08:00"}).status_code == 422  # whose eight o'clock?
    client.put(url, json={"until": SOON})
    v = client.get("/api/mail").json()
    assert ids(v["away"]) == ["ac1"] and v["away"][0]["until"] == SOON
    assert not v["later"] + v["important"] + v["new"] and not v["summary"]["points"] and not v["summary"]["rest"]
    # Gmail still has it in the inbox, unread.
    assert gmail.messages["c1"]["labelIds"] == ["INBOX", "UNREAD"] and not gmail.modified

    # Archived and brought back, it still waits for its day.
    client.post("/api/mail/archive", json={"threads": ["ac1"], "batch": "b"})
    assert kv_get("mail_undo_batches") and not client.get("/api/mail").json()["away"]
    client.post("/api/mail/undo", json={"batch": "b"})
    assert ids(client.get("/api/mail").json()["away"]) == ["ac1"]

    day_comes("mail_threads", "until")
    v = client.get("/api/mail").json()
    assert ids(v["later"]) == ["ac1"] and not v["away"]


def test_a_new_message_brings_it_back_sooner(gmail, client):  # noqa: F811
    gmail.add("c1", "Dinner?", days_ago=1)
    page(client)
    client.put("/api/mail/threads/ac1/later", json={"until": SOON})
    gmail.add("c2", "Re: Dinner?", thread="ac1", days_ago=-0.001)
    refresh()
    v = client.get("/api/mail").json()
    assert ids(v["later"]) == ["ac1"] and not v["away"]


def test_mail_kept_for_later_stays_past_the_month(gmail, client):  # noqa: F811
    gmail.add("c1", "Dinner?", days_ago=29)
    gmail.add("c2", "Lunch?", days_ago=29)
    page(client)
    client.put("/api/mail/threads/ac1/later", json={"until": SOON})
    for m in gmail.messages.values():
        m["internalDate"] = str(int(m["internalDate"]) - 5 * 86_400_000)
    refresh()
    v = client.get("/api/mail").json()
    assert ids(v["away"]) == ["ac1"] and v["away"][0]["unread"] and not v["new"]


def test_the_phone_is_told_when_an_email_comes_back(sends, client):  # noqa: F811
    from app import alerts

    def told():
        return [(a["title"], a["text"], a["url"]) for a in alerts.upcoming() if a["kind"] == "email"]

    sends.add("c1", "Dinner?", labels=("INBOX",), days_ago=1)
    ask(client)
    refresh()
    # Not yet: an answer may still come.
    assert told() == []
    day_comes()
    unanswered = ("No reply from Ola", "Rent", "/email?open=as1")
    assert told() == [unanswered]
    # Found out just now, though the day's moment had gone by: the phone leaves out what it hears of an hour late.
    [at] = [datetime.fromisoformat(a["at"]) for a in alerts.upcoming() if a["kind"] == "email"]
    assert datetime.now(UTC) - at < timedelta(seconds=30)

    # Kept until a day, the phone hears ahead, so it alerts with no connection too, and still when it asks a little late.
    client.put("/api/mail/threads/ac1/later", json={"until": SOON})
    kept = ("Reply to Sam Lee", "Dinner?", "/email?open=ac1")
    assert told() == [unanswered, kept]
    day_comes("mail_threads", "until")
    assert kept in told()

    client.put("/api/mail/threads/as1/nudge", json={"at": None})
    client.put("/api/mail/threads/ac1/later", json={"later": False})
    assert told() == []

    # Back already, because somebody wrote.
    client.put("/api/mail/threads/ac1/later", json={"until": SOON})
    sends.add("c2", "Re: Dinner?", thread="ac1", days_ago=-0.001)
    refresh()
    assert told() == []
