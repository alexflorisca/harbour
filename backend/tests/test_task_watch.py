"""Tasks that ask whether they're done, and ones waiting on someone, from emails as they come and go."""

import time
from datetime import date, datetime, timedelta

import pytest
from test_contacts import client, header, set_header, setup  # noqa: F401
from test_drive_and_trash import drain, install  # noqa: F401

NORTHWIND = "Northwind Insurance <service@northwind.co.uk>"
SMITH = "Dave Smith <dave.smith@britishgas.co.uk>"


def day(n):
    return (date.today() + timedelta(days=n)).isoformat()


@pytest.fixture
def mail(client, setup):  # noqa: F811
    """Sends an email through a sync and what follows it, as if a minute after the tasks were added."""
    from app import gmail_index
    from app.scheduler import queue_once

    def arrives(subject, body, sender=NORTHWIND, to=None, thread=None, minutes=1, **headers):
        mid = f"new{len(setup.messages)}"
        setup.add(mid, subject, body, sender="Me <me@example.com>" if to else sender, thread=thread,
                  labels=("SENT",) if to else ("INBOX",))
        setup.messages[mid]["internalDate"] = str(int((time.time() + 60 * minutes) * 1000))
        if to:
            set_header(setup, mid, "To", to)
        for name, value in headers.items():
            header(setup, mid, name.replace("_", "-"), value)
        queue_once("gmail_sync")
        drain()
        return setup.messages[mid]["threadId"]

    # They have written before, long ago.
    arrives("Welcome", "Hello.", minutes=-60 * 24 * 30)
    assert gmail_index.enabled()
    return arrives


@pytest.fixture
def ai_says(monkeypatch):
    """An AI that answers with `means` for every task, and what it was asked."""
    from app import ai

    class Says:
        means = "nothing"
        asked: list[str] = []

    says = Says()
    says.asked = []

    def ask_json(*, content, **_kw):
        says.asked.append(content)
        if isinstance(says.means, Exception):
            raise says.means
        return {"tasks": [{"n": n, "means": says.means} for n in range(1, 9)]}

    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "elsewhere", lambda: True)
    monkeypatch.setattr(ai, "ask_json", ask_json)
    return says


def add(client, text, **more):  # noqa: F811
    return client.post("/api/tasks", json={"text": text, **more}).json()["id"]


def shown(client, id_):  # noqa: F811
    return next(t for t in client.get("/api/tasks").json() if t["id"] == id_)


def asks(client, id_):  # noqa: F811
    a = shown(client, id_)["asks"]
    return a and (a["kind"], a["who"])


def wait(client, id_, until):  # noqa: F811
    r = client.patch(f"/api/tasks/{id_}", json={"waiting_until": until})
    assert r.status_code == 200, r.text
    return r.json()


# ---------- looks done ----------


def test_a_confirmation_makes_the_task_ask_and_never_ticks_it(client, mail):  # noqa: F811
    task = add(client, "Add Robin to Northwind")
    other = add(client, "Buy tea")
    mail("Your policy has been updated", "Robin has been added to your cover.")
    t = shown(client, task)
    assert t["done"] is False and t["asks"]["kind"] == "looks_done" and t["asks"]["who"] == "Northwind Insurance"
    assert t["asks"]["subject"] == "Your policy has been updated" and t["asks"]["link"].startswith("https://mail.google.com/")
    assert asks(client, other) is None
    # Not yet: it stops asking, and the same email doesn't ask again.
    wait(client, task, None)
    drain()
    assert asks(client, task) is None


@pytest.mark.parametrize("subject, body", [
    ("Your renewal", "Robin, please confirm your details and your policy is confirmed."),
    ("About Robin", "The change has not been processed. Your booking is confirmed only when you pay."),
    ("New car cover", "Your cover is confirmed for another year."),
    ("Hello Robin", "Here is our winter newsletter."),
])
def test_without_an_ai_only_plain_wording_about_the_task_counts(client, mail, subject, body):  # noqa: F811
    task = add(client, "Add Robin to Northwind")
    mail(subject, body)
    assert asks(client, task) is None


def test_the_ai_decides_when_there_is_one(client, mail, ai_says):  # noqa: F811
    task = add(client, "Add Robin to Northwind")
    mail("Your policy has been updated", "Robin has been added to your cover.")
    assert asks(client, task) is None and "Add Robin to Northwind" in ai_says.asked[0]
    ai_says.means = "done"
    mail("All sorted", "That's everything.")
    assert asks(client, task) == ("looks_done", "Northwind Insurance")
    # Someone else's email is about none of the tasks, so the AI isn't asked.
    before = len(ai_says.asked)
    mail("Lunch?", "Tuesday?", sender="Kit <kit@elsewhere.example>")
    assert len(ai_says.asked) == before


def test_private_emails_and_tasks_are_never_sent_to_the_ai(client, mail, ai_says):  # noqa: F811
    task = add(client, "Add Robin to Northwind")
    mail("Your policy has been updated", "Robin has been added. Card number: 4111 1111 1111 1111")
    # The plain wording still does.
    assert ai_says.asked == [] and asks(client, task) == ("looks_done", "Northwind Insurance")
    secret = add(client, "Tell Northwind the password: hunter22x")
    ai_says.means = "done"
    mail("Hello", "All fine.")
    assert ai_says.asked and "hunter22x" not in "".join(ai_says.asked) and asks(client, secret) is None


def test_an_email_waits_for_an_ai_that_is_down_and_isnt_lost(client, mail, ai_says):  # noqa: F811
    task = add(client, "Add Robin to Northwind")
    ai_says.means = ConnectionError("down")
    mail("Hello", "It's in place now.")
    assert asks(client, task) is None
    ai_says.means = "done"
    mail("Something else", "Hi.", sender="Kit <kit@elsewhere.example>")
    assert asks(client, task) == ("looks_done", "Northwind Insurance")


def test_old_mail_and_mail_from_before_the_task_says_nothing(client, mail, ai_says):  # noqa: F811
    ai_says.means = "done"
    task = add(client, "Add Robin to Northwind")
    mail("Your policy has been updated", "Robin has been added.", minutes=-10)
    mail("Your policy has been updated", "Robin has been added.", minutes=-60 * 24 * 9)
    assert asks(client, task) is None and ai_says.asked == []


def test_a_repeating_task_asks_only_when_its_time_is_near(client, mail, ai_says):  # noqa: F811
    ai_says.means = "done"
    far = add(client, "Pay Northwind", due=day(25), repeat="1m")
    near = add(client, "Pay Northwind again", due=day(1), repeat="1m")
    mail("Payment received", "Thank you.")
    assert asks(client, far) is None and asks(client, near) == ("looks_done", "Northwind Insurance")
    # Ticked, it moves on to next time with nothing left to ask.
    client.patch(f"/api/tasks/{near}", json={"done": True})
    assert asks(client, near) is None


def test_undoing_a_tick_brings_the_question_back(client, mail, ai_says):  # noqa: F811
    ai_says.means = "done"
    task = add(client, "Add Robin to Northwind")
    mail("Hello", "It's in place.")
    client.patch(f"/api/tasks/{task}", json={"done": True})
    assert client.get("/api/tasks", params={"done": True}).json()[0]["asks"] is None
    client.post(f"/api/tasks/{task}/untick", json={"due": None})
    assert asks(client, task) == ("looks_done", "Northwind Insurance")


# ---------- waiting ----------


def test_emailing_someone_offers_to_wait_and_their_reply_brings_it_back(client, mail, ai_says):  # noqa: F811
    task = add(client, "Get the boiler quote from Dave Smith", due=day(0))
    ai_says.means = "waiting"
    thread = mail("Quote", "Could you send the quote?", to=SMITH)
    assert asks(client, task) == ("wait", "Dave")
    t = wait(client, task, day(3))
    assert t["asks"] is None and (t["waiting"]["who"], t["waiting"]["until"]) == ("Dave", day(3))
    brief = client.get("/api/brief").json()
    assert brief["tasks"] == [] and client.get("/api/stats").json()["tasks_due"] == 0

    # An automatic answer isn't one.
    mail("Out of office", "Back Monday.", sender=SMITH, thread=thread, Auto_Submitted="auto-replied")
    assert shown(client, task)["waiting"]
    ai_says.means = "answer"
    mail("Re: Quote", "Which boiler is it?", sender=SMITH, thread=thread)
    assert asks(client, task) == ("replied", "Dave") and shown(client, task)["waiting"] is None
    assert [t["id"] for t in client.get("/api/brief").json()["tasks"]] == [task]


def test_a_reply_as_a_new_conversation_counts_even_without_an_ai(client, mail):  # noqa: F811
    task = add(client, "Get the boiler quote from Dave Smith")
    wait(client, task, day(7))
    mail("Boiler", "Which boiler is it?", sender=SMITH)
    assert asks(client, task) == ("replied", "Dave")


def test_a_newsletter_from_whoever_it_waits_on_isnt_a_reply(client, mail):  # noqa: F811
    task = add(client, "Add Robin to Northwind")
    wait(client, task, day(7))
    mail("Winter news", "Ten tips.", List_Unsubscribe="<mailto:u@northwind.co.uk>")
    assert shown(client, task)["waiting"]["who"] == "Northwind"


def test_with_no_reply_it_comes_back_on_its_day_and_asks(client, mail):  # noqa: F811
    from app.db import transaction

    task = add(client, "Get the boiler quote from Dave Smith")
    wait(client, task, day(2))
    with transaction() as c:
        c.execute("UPDATE task_watch SET until = ?, since = ?", (day(0), f"{day(-2)}T10:00:00"))
    assert asks(client, task) == ("no_reply", "Dave") and shown(client, task)["waiting"] is None
    assert wait(client, task, day(3))["waiting"]["until"] == day(3)


def test_a_task_due_sooner_comes_back_on_the_day_its_due(client):  # noqa: F811
    from app.db import transaction

    task = add(client, "Ask the council", due=day(2))
    assert wait(client, task, day(7))["waiting"]["until"] == day(2)
    with transaction() as c:
        c.execute("UPDATE task_watch SET since = ?", (f"{day(-3)}T10:00:00",))
        c.execute("UPDATE tasks SET due = ?", (day(0),))
    assert asks(client, task) == ("no_reply", "")
    assert client.get("/api/stats").json()["tasks_due"] == 1


def test_a_waiting_task_is_quiet_until_it_is_back(client, monkeypatch):  # noqa: F811
    from app import alerts, gcal, glance

    monkeypatch.setattr(gcal, "connected", lambda: False)

    at = (datetime.now() + timedelta(hours=1)).strftime("%H:%M")
    today = date.today().isoformat() if at > datetime.now().strftime("%H:%M") else day(1)
    task = add(client, "Ring the plumber", due=today, time=at)

    def keys():
        return {a["key"] for a in alerts.upcoming()}

    assert f"task:{task}:{today}T{at}" in keys() and f"day:{today}" in keys()
    if today == date.today().isoformat():
        wait(client, task, day(4))
        assert not {k for k in keys() if task in k or k == f"day:{today}"}
        things = glance.build(date.today())["days"][today]["things"]
        assert things == []


def test_what_cant_wait(client):  # noqa: F811
    parent = add(client, "Move house")
    child = add(client, "Ring the van people", parent_id=parent)
    for id_, until in ((parent, day(0)), (parent, "soon"), (child, day(2))):
        assert client.patch(f"/api/tasks/{id_}", json={"waiting_until": until}).status_code == 400
    client.patch(f"/api/tasks/{parent}", json={"waiting_until": day(2)})
    client.delete(f"/api/tasks/{parent}")
    from app.db import connect

    with connect() as c:
        assert c.execute("SELECT count(*) FROM task_watch").fetchone()[0] == 0


def test_writing_the_email_a_task_is_about_finishes_it_without_an_ai(client, mail):  # noqa: F811
    from app import gmail_index

    thread = mail("Dates?", "Which dates suit?", sender=SMITH, minutes=-5)
    link = gmail_index.web_link(thread)
    reply = add(client, "Reply to Dave with the dates", link=link, link_title="Dates?")
    chase = add(client, "Book the visit", link=link, link_title="Dates?")
    mail("Re: Dates?", "The 4th or the 5th?", to=SMITH, thread=thread)
    assert asks(client, reply) == ("looks_done", "Dave") and asks(client, chase) == ("wait", "Dave")


def test_ask_can_say_what_is_waited_for(client):  # noqa: F811
    from app import records

    task = add(client, "Get the boiler quote from Dave Smith")
    wait(client, task, day(2))
    assert "Waiting for Dave to reply" in next(r for r in records._tasks([]) if r["id"] == task)["text"]
