"""Several Google accounts: each with Gmail, Drive and Calendar ticked or not, and only what's ticked used."""

import json

import pytest

from test_drive_and_trash import connect_google, drain, install, sql  # noqa: F401
from test_gmail import FakeGmail, client  # noqa: F401

from app.mailboxes import gmail as gmailbox

WORK = "g-work"


def add_work_account(scopes=None):
    """Another Google account, as adding it from Settings would leave it."""
    from app.importers import gdrive

    sign_in = gdrive.SignIn(
        credentials={"scopes": scopes or gdrive.EXTRA_SCOPES, "refresh_token": "refresh-work"},
        google_id=WORK, email="me@work.example", email_verified=True, name="Me at work", picture=None)
    return gdrive.add_account(sign_in)


@pytest.fixture
def two_mailboxes(install, monkeypatch):  # noqa: F811
    """The main account's Gmail and a work account's, each answering only for itself."""
    from app.importers import gdrive

    main, work = FakeGmail(), FakeGmail()
    boxes = {gdrive.MAIN: main, WORK: work}
    monkeypatch.setattr(gmailbox, "_get", lambda path, **params: boxes[gdrive.current()].get(path, **params))
    connect_google(scopes=[*gdrive.SCOPES, gdrive.GMAIL_SCOPE, gdrive.CALENDAR_SCOPE])
    add_work_account()
    return main, work


def items_from(source):
    from app.db import connect

    with connect() as c:
        return sorted(r["title"] for r in c.execute("SELECT title FROM items WHERE source = ?", (source,)))


def test_settings_of_each_account_are_kept_apart(install):  # noqa: F811
    from app.db import kv_get, kv_set
    from app.importers import gdrive

    connect_google(scopes=[*gdrive.SCOPES, gdrive.GMAIL_SCOPE])
    add_work_account()
    assert gdrive.account_ids() == [gdrive.MAIN, WORK]
    with gdrive.using(WORK):
        kv_set(gdrive.key("gmail_history_id"), "7")
        assert gdrive.granted_scopes() >= set(gdrive.EXTRA_SCOPES)
        assert gdrive.email_of() == "me@work.example"
    assert kv_get("gmail_history_id") is None and kv_get("gmail_history_id@g-work") == "7"
    # Calendar is allowed for work but not for the main account; Drive for both.
    assert gdrive.with_service("calendar") == [WORK]
    assert gdrive.with_service("drive") == [gdrive.MAIN, WORK]


def test_the_main_account_cannot_be_added_twice(install):  # noqa: F811
    from app.db import kv_set
    from app.importers import gdrive

    connect_google()
    kv_set("google_email", "Me@Home.example")
    sign_in = gdrive.SignIn(credentials={}, google_id="g-home", email="me@home.example", email_verified=True,
                            name="", picture=None)
    with pytest.raises(gdrive.SameAccount):
        gdrive.add_account(sign_in)
    assert gdrive.extra_accounts() == []


def test_jobs_run_as_the_account_that_queued_them(install):  # noqa: F811
    from app.jobs import registry
    from app.db import connect
    from app.importers import gdrive
    from app.scheduler import queue_once

    seen = []
    registry.HANDLERS["test_account"] = lambda item_id, payload: seen.append(gdrive.current())
    try:
        assert queue_once("test_account")
        with gdrive.using(WORK):
            # One of each job per account: the main account's waiting job doesn't hold the work account's back.
            assert queue_once("test_account")
            assert not queue_once("test_account")
        drain()
    finally:
        del registry.HANDLERS["test_account"]
    assert sorted(seen) == [gdrive.MAIN, WORK]
    with connect() as c:
        payloads = [json.loads(r[0]) for r in c.execute("SELECT payload FROM jobs WHERE type = 'test_account'")]
    assert {p.get("account", "") for p in payloads} == {gdrive.MAIN, WORK}


def test_mail_from_both_accounts_is_searchable_and_unticking_one_drops_only_its_mail(two_mailboxes, client):  # noqa: F811
    from app import gmail_index
    from app.importers import gdrive

    main, work = two_mailboxes
    main.add("m1", "Dinner on Friday", "See you at eight")
    work.add("w1", "Quarterly report", "Numbers attached")
    for account in (gdrive.MAIN, WORK):
        with gdrive.using(account):
            gmail_index.sync()
    assert items_from("gmail") == ["Dinner on Friday", "Quarterly report"]

    found = client.get("/api/items", params={"q": "quarterly"}).json()["items"]
    assert len(found) == 1 and "authuser=me%40example.com" in found[0]["email"]["link"]

    status = client.get("/api/gmail/status").json()
    assert [(a["account"], a["messages"]) for a in status["accounts"]] == [("main", 1), (WORK, 1)]

    r = client.put(f"/api/google/accounts/{WORK}/services/gmail", json={"on": False})
    assert r.status_code == 200 and r.json()["services"]["gmail"] == {"on": False, "granted": True}
    assert items_from("gmail") == ["Dinner on Friday"]
    with gdrive.using(WORK):
        assert not gmail_index.enabled()
    # Unticked stays unticked: the scheduler leaves it alone.
    from app import scheduler

    scheduler.tick()
    drain()
    assert items_from("gmail") == ["Dinner on Friday"]

    # Ticked again, it is read afresh.
    client.put(f"/api/google/accounts/{WORK}/services/gmail", json={"on": True})
    drain()
    assert items_from("gmail") == ["Dinner on Friday", "Quarterly report"]


def test_accounts_are_listed_and_another_can_be_removed(two_mailboxes, client):  # noqa: F811
    from app import gmail_index
    from app.importers import gdrive

    _, work = two_mailboxes
    work.add("w1", "Quarterly report", "Numbers attached")
    for account in (gdrive.MAIN, WORK):
        with gdrive.using(account):
            gmail_index.sync()
    listed = client.get("/api/google/accounts").json()["accounts"]
    assert [(a["id"], a["main"], a["email"]) for a in listed] == [("main", True, "me@example.com"),
                                                                    (WORK, False, "me@work.example")]
    assert listed[0]["services"]["calendar"] == {"on": True, "granted": True}
    assert client.delete("/api/google/accounts/main").status_code == 400

    assert client.delete(f"/api/google/accounts/{WORK}").status_code == 204
    assert [a["id"] for a in client.get("/api/google/accounts").json()["accounts"]] == ["main"]
    assert items_from("gmail") == []
    with gdrive.using(WORK):
        assert gdrive.granted_scopes() == set()


def test_calendar_events_come_from_every_ticked_account(install, monkeypatch, client):  # noqa: F811
    from app import gcal
    from app.importers import gdrive

    connect_google(scopes=[*gdrive.SCOPES, gdrive.CALENDAR_SCOPE])
    add_work_account()
    events = {
        gdrive.MAIN: {"id": "a", "summary": "Dentist", "start": {"dateTime": "2026-12-06T09:30:00Z"},
                      "end": {"dateTime": "2026-12-06T10:00:00Z"}},
        WORK: {"id": "b", "summary": "Stand-up", "start": {"dateTime": "2026-12-06T08:00:00Z"},
               "end": {"dateTime": "2026-12-06T08:15:00Z"}},
    }
    added = []

    class Reply:
        def __init__(self, data):
            self.data = data

        def json(self):
            return self.data

    def call(method, url, **kw):
        if method == "POST":
            added.append(gdrive.current())
            return Reply({"id": "new", "summary": kw["json"]["summary"], **{k: kw["json"][k] for k in ("start", "end")}})
        if url.endswith("/calendars/primary"):
            raise gdrive.DriveError("Drive API 403: Request had insufficient authentication scopes.")
        return Reply({"timeZone": "Europe/London", "items": [events[gdrive.current()]]})

    monkeypatch.setattr(gdrive, "call", call)
    gcal._cache.clear()
    from datetime import date

    found = gcal.events(date(2026, 12, 6))
    assert [(e["title"], e["account"]) for e in found] == [("Stand-up", "me@work.example"), ("Dentist", None)]

    gcal.sync()
    assert sorted(r["title"] for r in sql("SELECT title FROM calendar_events")) == ["Dentist", "Stand-up"]

    # Unticked, the work calendar is left out at once, and new events go to the main account.
    client.put(f"/api/google/accounts/{WORK}/services/calendar", json={"on": False})
    assert [r["title"] for r in sql("SELECT title FROM calendar_events")] == ["Dentist"]
    assert sql("SELECT 1 FROM jobs WHERE type = 'calendar_sync' AND status = 'pending'")
    assert [e["title"] for e in gcal.events(date(2026, 12, 6))] == ["Dentist"]
    gcal.add("Call Sam · 14:30", date(2026, 12, 7))
    assert added == [gdrive.MAIN]

    # With only the work calendar ticked, new events go there.
    client.put(f"/api/google/accounts/{WORK}/services/calendar", json={"on": True})
    client.put("/api/google/accounts/main/services/calendar", json={"on": False})
    gcal.add("Review", date(2026, 12, 7))
    assert added == [gdrive.MAIN, WORK]


def test_a_new_event_goes_to_the_calendar_chosen_and_the_next_starts_there(install, monkeypatch, client):  # noqa: F811
    from app import gcal, voice
    from app.db import kv_set
    from app.importers import gdrive

    connect_google(scopes=[*gdrive.SCOPES, gdrive.CALENDAR_SCOPE])
    add_work_account()
    kv_set("google_email", "me@example.com")
    client.put(f"/api/google/accounts/{WORK}/label", json={"label": "Work"})
    added = []

    class Reply:
        def __init__(self, data):
            self.data = data

        def json(self):
            return self.data

    def call(method, url, **kw):
        if method == "POST":
            added.append((gdrive.current(), kw["json"]["summary"]))
            return Reply({"id": f"e{len(added)}", "summary": kw["json"]["summary"], "htmlLink": "https://calendar.google.com/x",
                          **{k: kw["json"][k] for k in ("start", "end")}})
        return Reply({"timeZone": "Europe/London", "items": []})

    monkeypatch.setattr(gdrive, "call", call)

    def usual():
        caps = client.get("/api/settings").json()
        assert caps["calendars"] == [{"id": "", "name": "me@example.com"}, {"id": WORK, "name": "Work"}]
        return caps["calendar_writer"]

    def add(title, **more):
        return client.post("/api/calendar/events", json={"title": title, "day": "2027-03-04", **more})

    # Until one is chosen, the main account's.
    assert usual() == gdrive.MAIN
    assert add("Lunch").status_code == 201 and added[-1] == (gdrive.MAIN, "Lunch")
    assert add("Review", account=WORK).json()["account_id"] == WORK and added[-1] == (WORK, "Review")
    assert usual() == WORK
    assert add("Stand-up").status_code == 201 and added[-1] == (WORK, "Stand-up")

    # Spoken events say where they will go, and go where that was changed to.
    action = voice.plan("schedule lunch with Sam tomorrow at 1pm")[0]
    assert action["account"] == WORK and [c["name"] for c in action["calendars"]] == ["me@example.com", "Work"]
    assert voice.apply([{**action, "account": gdrive.MAIN}])["failed"] == []
    assert added[-1][0] == gdrive.MAIN and usual() == gdrive.MAIN

    # A booking from an email.
    note = client.post("/api/items", json={"title": "Booking", "body_html": "<p>x</p>"}).json()
    booking = client.post(f"/api/items/{note['id']}/reminders", json={"due": "2027-03-04", "text": "Clinic · 14:45"}).json()
    r = client.post(f"/api/reminders/{booking['id']}/calendar", params={"account": WORK})
    assert r.json()["calendar_link"] and added[-1] == (WORK, "Clinic")

    # One that has since been unticked is refused rather than swapped for another, and stops being the usual one.
    client.put(f"/api/google/accounts/{WORK}/services/calendar", json={"on": False})
    before = len(added)
    r = add("Secret", account=WORK)
    assert r.status_code == 502 and "Choose another" in r.json()["detail"] and len(added) == before
    assert gcal.writer() == gdrive.MAIN
    assert "calendars" not in voice.plan("schedule lunch with Sam tomorrow at 1pm")[0]


def test_adding_an_account_keeps_it_for_whoever_started_and_signs_nobody_in(install, monkeypatch, client):  # noqa: F811
    from app import accounts
    from app.core import google
    from app.importers import gdrive

    monkeypatch.setattr(gdrive, "configured", lambda: True)
    connect_google(scopes=[*gdrive.SCOPES, gdrive.GMAIL_SCOPE])
    started = {}

    def start(state, code_verifier, back, poll, started_by=None, add=False, app=None):
        started.update(state=state, add=add)
        return accounts.Started(nonce="nonce-1", poll=None)

    monkeypatch.setattr(accounts, "start_sign_in", start)
    r = client.get("/api/google/accounts/connect")
    assert r.status_code == 200 and "select_account" in r.json()["url"] and started["add"]
    assert "contacts" not in r.json()["url"]

    pending = {"state": "s1", "back": "/settings?tab=connections", "poll_hash": None, "code_verifier": "v",
               "nonce_hash": None, "started_by": "u1", "adding": 1}
    monkeypatch.setattr(accounts, "pending_sign_in", lambda state: dict(pending))
    monkeypatch.setattr(accounts, "started_here", lambda p, nonce: nonce == "nonce-1")
    monkeypatch.setattr(accounts, "end_sign_in", lambda state: None)
    monkeypatch.setattr(gdrive, "finish_auth", lambda state, code, verifier, add=False: gdrive.SignIn(
        credentials={"scopes": [gdrive.GMAIL_SCOPE], "refresh_token": "r"}, google_id=WORK,
        email="me@work.example", email_verified=True, name="", picture=None))

    # Finished in another browser, it waits for a yes rather than adding the account.
    client.cookies.clear()
    r = client.get("/api/integrations/gdrive/callback", params={"state": "s1", "code": "c1"}, follow_redirects=False)
    assert r.status_code == 200, r.headers.get("location")
    assert "Yes, add it" in r.text and gdrive.extra_accounts() == []

    client.cookies.set("recall_signin", "nonce-1", path="/api")
    r = client.get("/api/integrations/gdrive/callback", params={"state": "s1", "code": "c1"}, follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"].endswith("google=added")
    assert [a["email"] for a in gdrive.extra_accounts()] == ["me@work.example"]
    assert "recall_session" not in r.headers.get("set-cookie", "")
    assert google  # the routes module is what serves these


def test_a_new_accounts_sync_starts_while_another_account_is_syncing(install):  # noqa: F811
    from app.jobs import queue
    from app.importers import gdrive
    from app.scheduler import queue_once

    connect_google()
    add_work_account()
    queue_once("gmail_sync")
    main_scan = queue.claim(long=True)
    assert main_scan and main_scan[1] == "gmail_sync"
    # A full rescan of the main account queued behind its running one waits for it...
    queue_once("gmail_sync", {"full": True})
    assert queue.claim(long=True) is None
    # ...but the work account's sync goes ahead on the other long thread.
    with gdrive.using(WORK):
        queue_once("gmail_sync")
    work_scan = queue.claim(long=True)
    assert work_scan and work_scan[3].get("account") == WORK


def test_signing_in_again_goes_to_that_account(install, client, monkeypatch):  # noqa: F811
    from urllib.parse import parse_qs, urlsplit

    from app.db import kv_set
    from app.importers import gdrive

    monkeypatch.setattr(gdrive, "configured", lambda: True)
    connect_google()
    kv_set("google_email", "me@home.example")
    add_work_account()

    def asked(path, **params):
        r = client.get(path, params=params)
        assert r.status_code == 200, r.text
        return parse_qs(urlsplit(r.json()["url"]).query)

    main = asked("/api/integrations/google/connect")
    assert main["login_hint"] == ["me@home.example"] and main["prompt"] == ["consent"]
    work = asked("/api/google/accounts/connect", account=WORK)
    assert work["login_hint"] == ["me@work.example"] and work["prompt"] == ["consent"]
    assert "contacts" not in work["scope"][0]
    # A new one is still for the person to pick.
    new = asked("/api/google/accounts/connect")
    assert "login_hint" not in new and "select_account" in new["prompt"][0]
    assert client.get("/api/google/accounts/connect", params={"account": "g-gone"}).status_code == 404

    # Once disconnected, any account can become the main one.
    assert client.delete("/api/integrations/gdrive").status_code == 204
    assert "login_hint" not in asked("/api/integrations/google/connect")
    assert [a["id"] for a in client.get("/api/google/accounts").json()["accounts"]] == [WORK]


def test_another_account_picked_by_mistake_does_not_replace_the_main_one(install, client, monkeypatch):  # noqa: F811
    from app import accounts
    from app.db import kv_get, kv_set
    from app.importers import gdrive

    connect_google()
    kv_set("google_email", "me@home.example")
    add_work_account()
    before = kv_get("gdrive_credentials")
    monkeypatch.setattr(accounts, "pending_sign_in", lambda state: {
        "state": state, "back": "/settings", "poll_hash": None, "code_verifier": "v", "nonce_hash": None,
        "started_by": None, "adding": 0})
    monkeypatch.setattr(accounts, "started_here", lambda p, nonce: True)
    monkeypatch.setattr(gdrive, "finish_auth", lambda *a, **k: gdrive.SignIn(
        credentials={"refresh_token": "other"}, google_id=WORK, email="me@work.example", email_verified=True,
        name="", picture=None))
    r = client.get("/api/integrations/gdrive/callback", params={"state": "s1", "code": "c1"}, follow_redirects=False)
    assert r.status_code == 400 and "already one of your other accounts" in r.text
    assert kv_get("gdrive_credentials") == before and kv_get("google_email") == "me@home.example"


@pytest.fixture
def google_knows(install, monkeypatch):  # noqa: F811
    """The refresh tokens Google accepts. The connection saved for work is one of them."""
    from google.auth.exceptions import RefreshError
    from google.oauth2 import credentials

    from app.importers import gdrive

    known = {"refresh-work"}

    def refresh(self, request):
        if self.refresh_token not in known:
            raise RefreshError("invalid_grant: Token has been expired or revoked.")
        self.token = "fresh"

    monkeypatch.setattr(credentials.Credentials, "refresh", refresh)
    monkeypatch.setattr(credentials.Credentials, "valid", property(lambda self: self.token == "fresh"))
    monkeypatch.setattr(gdrive, "_creds", {})
    add_work_account()
    save_work("refresh-work")
    return known


def save_work(token):
    from app.db import kv_set
    from app.importers import gdrive

    kv_set(gdrive.key("gdrive_credentials", WORK), json.dumps(
        {"refresh_token": token, "client_id": "c", "client_secret": "s", "token": None, "scopes": gdrive.EXTRA_SCOPES}))


def test_an_old_connection_refused_after_signing_in_again_does_not_mark_the_new_one(google_knows):
    from app.importers import gdrive

    with gdrive.using(WORK):
        save_work("refresh-old")
        with pytest.raises(gdrive.NotConnected):
            gdrive._credentials()
        assert "refused" in gdrive.last_error()

        # Signed in again through another Harbour, while this one still holds what it read before.
        save_work("refresh-work")
        gdrive.kv_set(gdrive.key("gdrive_error"), None)
        assert gdrive._credentials().refresh_token == "refresh-work"
        assert gdrive.last_error() is None


def test_an_account_marked_as_refused_is_asked_about_again_and_carries_on(google_knows):
    from app import scheduler
    from app.importers import gdrive

    with gdrive.using(WORK):
        gdrive.kv_set(gdrive.key("gdrive_error"), "Google refused the saved connection.")
        google_knows.clear()
        scheduler.tick()
        assert gdrive.last_error() and gdrive.kv_get(gdrive.key("gmail_sync_started")) is None

        google_knows.add("refresh-work")
        scheduler.tick()
        assert gdrive.last_error(), "not more than once an hour"
        gdrive.kv_set(gdrive.key("gdrive_asked_again"), "2020-01-01T00:00:00+00:00")
        assert scheduler.tick()
        assert gdrive.last_error() is None
