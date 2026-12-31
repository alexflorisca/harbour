"""Signing in with Google, invitations, and each person's library being their own."""

from urllib.parse import parse_qs, urlparse

import pytest
from test_drive_and_trash import install  # noqa: F401

OWNER = "owner@example.com"


@pytest.fixture
def server(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    # Loaded before accounts are turned on, so the app keeps neutral settings for the tests after these.
    from app import main, tenant
    from app.config import get_settings
    from app.core import common
    from app.db import init_db
    from app.importers import gdrive

    for key, value in {
        "HARBOUR_DATA_DIR": str(tmp_path / "data"), "HARBOUR_AI": "off", "HARBOUR_APP_TOKEN": "owner-token-long-enough",
        "HARBOUR_STORAGE_BACKEND": "local", "HARBOUR_LAYOUT": "off", "HARBOUR_AUTO_TITLES": "off",
        "HARBOUR_SEMANTIC": "off", "HARBOUR_OWNER_EMAIL": OWNER, "HARBOUR_GOOGLE_CLIENT_ID": "id",
        "HARBOUR_GOOGLE_CLIENT_SECRET": "secret", "HARBOUR_PUBLIC_URL": "http://testserver",
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    tenant.forget_ready()
    init_db()
    monkeypatch.setattr(common, "settings", get_settings())

    def finish(state, code, verifier):
        google_id, email = code.split(":")
        return gdrive.SignIn(credentials={"token": "t", "refresh_token": "r", "scopes": [gdrive.READ_SCOPE]},
                             google_id=google_id, email=email, email_verified=True, name=email.split("@")[0].title(),
                             picture=None)

    monkeypatch.setattr(gdrive, "finish_auth", finish)
    yield lambda: TestClient(main.app)
    get_settings.cache_clear()
    tenant.forget_ready()


def sign_in(client, google_id, email, back="/"):
    to_google = client.get("/api/auth/google", params={"back": back}, follow_redirects=False)
    assert to_google.status_code == 307 and to_google.headers["location"].startswith("https://accounts.google.com/")
    state = parse_qs(urlparse(to_google.headers["location"]).query)["state"][0]
    return client.get("/api/integrations/gdrive/callback", params={"state": state, "code": f"{google_id}:{email}"},
                      follow_redirects=False)


def test_nothing_is_open_until_you_sign_in(server):
    refused = server().get("/api/items")
    assert refused.status_code == 401 and refused.json()["sign_in"] == "google"


def test_the_owner_signs_in_with_google_and_gets_the_existing_library(server, tmp_path):
    from app.db import connect

    with connect() as c:
        c.execute("INSERT INTO notebooks (id, name, created_at) VALUES ('nb', 'Already here', '2026-01-01')")
    owner = server()
    back = sign_in(owner, "g-owner", OWNER, back="/contacts")
    assert back.status_code == 307 and back.headers["location"] == "/contacts?google=connected"
    assert "Already here" in {n["name"] for n in owner.get("/api/notebooks").json()}
    me = owner.get("/api/settings").json()["account"]
    assert (me["email"], me["owner"]) == (OWNER, True)


def test_only_invited_people_get_in_and_each_has_their_own_library(server, tmp_path):
    owner, friend = server(), server()
    sign_in(owner, "g-owner", OWNER)
    turned_away = sign_in(friend, "g-friend", "friend@example.com")
    assert turned_away.status_code == 400 and "been invited" in turned_away.text
    assert friend.get("/api/items").status_code == 401

    assert owner.post("/api/accounts/invites", json={"email": "Friend@Example.com"}).status_code == 204
    assert sign_in(friend, "g-friend", "friend@example.com").status_code == 307

    mine = owner.post("/api/items", json={"title": "Owner's note", "body_html": "<p>private</p>"}).json()
    theirs = friend.post("/api/items", json={"title": "Friend's note", "body_html": "<p>also private</p>"}).json()
    assert [i["title"] for i in owner.get("/api/items").json()["items"]] == ["Owner's note"]
    assert [i["title"] for i in friend.get("/api/items").json()["items"]] == ["Friend's note"]
    assert friend.get(f"/api/items/{mine['id']}").status_code == 404
    assert owner.get(f"/api/items/{theirs['id']}").status_code == 404
    assert (tmp_path / "data" / "users" / "g-friend" / "recall.db").exists()

    people = owner.get("/api/accounts").json()
    assert {u["email"] for u in people["users"]} == {OWNER, "friend@example.com"} and people["invites"] == []
    assert friend.get("/api/accounts").status_code == 403


def test_background_jobs_run_in_each_persons_library(server):
    from app import tenant, worker

    owner, friend = server(), server()
    sign_in(owner, "g-owner", OWNER)
    owner.post("/api/accounts/invites", json={"email": "friend@example.com"})
    sign_in(friend, "g-friend", "friend@example.com")
    friend.post("/api/items", json={"title": "", "body_html": "<p>" + "Text long enough to need a title. " * 5 + "</p>"})

    people = tenant.everyone()
    assert {u.email for u in people} == {OWNER, "friend@example.com"}
    for user in people:
        with tenant.use(user):
            while worker.run_once():
                pass
    for user in people:
        with tenant.use(user):
            from app.db import connect

            with connect() as c:
                assert not c.execute("SELECT 1 FROM jobs WHERE status IN ('pending', 'running')").fetchone()


def test_the_phone_app_signs_in_with_the_code_the_phones_browser_shows(server):
    import re

    app, browser = server(), server()
    started = app.get("/api/auth/google", params={"poll": True}).json()
    assert set(started) == {"url", "poll"}
    state = parse_qs(urlparse(started["url"]).query)["state"][0]
    assert app.get("/api/auth/google/poll", params={"secret": started["poll"]}).json() == {"ready": False, "error": None}

    page = browser.get("/api/integrations/gdrive/callback", params={"state": state, "code": f"g-owner:{OWNER}"})
    assert "someone sent you this link" in page.text and not re.search(r"[A-Z2-9]{4}-[A-Z2-9]{4}", page.text)
    assert app.get("/api/auth/google/poll", params={"secret": started["poll"]}).json()["ready"] is False
    # Only the browser that signed in can ask for the code.
    assert server().post("/api/auth/google/reveal", data={"state": state}).status_code == 400
    shown = browser.post("/api/auth/google/reveal", data={"state": state})
    code = re.search(r"[A-Z2-9]{4}-[A-Z2-9]{4}", shown.text).group()
    assert browser.get("/api/items").status_code == 401
    # Signing in to Google alone lets nobody in: whoever started it needs the code only that browser saw.
    assert app.get("/api/auth/google/poll", params={"secret": started["poll"]}).json()["ready"] is True
    assert app.get("/api/items").status_code == 401

    assert app.post("/api/auth/google/code", json={"secret": started["poll"], "code": "AAAA-AAAA"}).status_code == 400
    assert app.post("/api/auth/google/code", json={"secret": started["poll"], "code": code.lower()}).status_code == 200
    assert app.get("/api/items").status_code == 200
    assert app.get("/api/auth/google/poll", params={"secret": started["poll"]}).status_code == 404


@pytest.mark.parametrize(("kind", "link"), [("phone", "harbour://signed-in?code="), ("computer", "recall://search?q=sign-in:")])
def test_the_browser_takes_the_person_back_into_the_app_that_started_it(server, kind, link):
    import re

    app, browser, other = server(), server(), server()
    started = app.get("/api/auth/google", params={"poll": True, "app": kind}).json()
    others = other.get("/api/auth/google", params={"poll": True, "app": kind}).json()
    state = parse_qs(urlparse(started["url"]).query)["state"][0]
    asked = browser.get("/api/integrations/gdrive/callback", params={"state": state, "code": f"g-owner:{OWNER}"})
    # Nothing opens until the person says they started it.
    assert link not in asked.text and "someone sent you this link" in asked.text
    shown = browser.post("/api/auth/google/reveal", data={"state": state}).text
    code = re.search(re.escape(f'href="{link}') + r"([A-Z2-9]{4}-[A-Z2-9]{4})\"", shown).group(1)
    assert f'content="0;url={link}{code}"' in shown and "type this code" in shown
    # The link has nothing in it that would let whoever catches it in, nor sign in an app waiting for another sign-in.
    assert started["poll"] not in shown
    assert other.post("/api/auth/google/code", json={"secret": others["poll"], "code": code}).status_code == 400
    assert app.post("/api/auth/google/code", json={"secret": started["poll"], "code": code}).status_code == 200
    assert app.get("/api/items").status_code == 200


def test_an_app_can_only_name_the_links_harbour_knows(server):
    assert server().get("/api/auth/google", params={"poll": True, "app": "https://example.com"}).status_code == 422


def test_a_few_wrong_codes_end_the_phone_sign_in(server):
    app, browser = server(), server()
    started = app.get("/api/auth/google", params={"poll": True}).json()
    state = parse_qs(urlparse(started["url"]).query)["state"][0]
    browser.get("/api/integrations/gdrive/callback", params={"state": state, "code": f"g-owner:{OWNER}"})
    browser.post("/api/auth/google/reveal", data={"state": state})
    for _ in range(5):
        assert app.post("/api/auth/google/code", json={"secret": started["poll"], "code": "AAAA-AAAA"}).status_code == 400
    assert app.get("/api/auth/google/poll", params={"secret": started["poll"]}).status_code == 404


def test_a_sign_in_link_started_by_someone_else_is_refused(server):
    attacker, victim = server(), server()
    to_google = attacker.get("/api/auth/google", follow_redirects=False)
    state = parse_qs(urlparse(to_google.headers["location"]).query)["state"][0]
    refused = victim.get("/api/integrations/gdrive/callback", params={"state": state, "code": f"g-owner:{OWNER}"},
                         follow_redirects=False)
    assert refused.status_code == 400 and "started somewhere else" in refused.text
    assert victim.get("/api/items").status_code == 401


def test_reconnecting_from_the_mac_app_finishes_in_the_system_browser(server):
    # The Mac app's web view starts it; Google's page opens in the system browser, which has no sign-in cookie.
    app, system_browser = server(), server()
    sign_in(app, "g-owner", OWNER)
    url = app.get("/api/integrations/google/connect").json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    done = system_browser.get("/api/integrations/gdrive/callback", params={"state": state, "code": f"g-owner:{OWNER}"},
                              follow_redirects=False)
    assert done.status_code == 200 and "Google is connected" in done.text
    # It connects Google for the person who started it, and signs nobody in to the other browser.
    assert system_browser.get("/api/items").status_code == 401
    assert app.get("/api/settings").json()["gdrive_connected"]


def test_a_reconnect_link_only_works_for_the_google_account_that_started_it(server):
    owner, friend = server(), server()
    sign_in(owner, "g-owner", OWNER)
    owner.post("/api/accounts/invites", json={"email": "friend@example.com"})
    url = owner.get("/api/integrations/google/connect").json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    refused = friend.get("/api/integrations/gdrive/callback", params={"state": state, "code": "g-friend:friend@example.com"},
                         follow_redirects=False)
    assert refused.status_code == 400 and "the Google account you use" in refused.text
    assert friend.get("/api/items").status_code == 401


def test_without_accounts_google_sign_in_is_closed(install):  # noqa: F811
    from fastapi.testclient import TestClient

    from app.main import app

    assert TestClient(app).get("/api/auth/google", follow_redirects=False).status_code == 404


def test_the_app_token_still_works_and_stands_for_the_owner(server):
    agent = server()
    agent.headers["Authorization"] = "Bearer owner-token-long-enough"
    assert agent.get("/api/settings").json()["account"]["owner"] is True
    agent.headers["Authorization"] = "Bearer wrong"
    assert agent.get("/api/items").status_code == 401


def test_signing_out_ends_the_session(server):
    owner = server()
    sign_in(owner, "g-owner", OWNER)
    assert owner.post("/api/auth/signout").status_code == 204
    assert owner.get("/api/items").status_code == 401


def test_no_api_route_answers_without_signing_in(server):
    """Every route under /api and /mcp refuses a request with no session or token, apart from the sign-in ones."""
    from fastapi.routing import APIRoute

    from app import main

    open_paths = {"/api/health", "/api/auth/check", "/api/integrations/gdrive/callback", "/api/calendar.ics",
                  "/api/auth/google", "/api/auth/google/poll", "/api/auth/google/code", "/api/auth/google/reveal",
                  "/api/auth/signout"}
    client = server()
    checked = 0
    for route in main.app.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/api") or route.path in open_paths:
            continue
        path = route.path.replace("{", "").replace("}", "").replace(":path", "")
        for method in route.methods - {"HEAD", "OPTIONS"}:
            response = client.request(method, path)
            assert response.status_code == 401, f"{method} {route.path} answered {response.status_code}"
            checked += 1
    assert checked > 50
    assert client.post("/mcp/", json={}).status_code == 401


def test_each_person_is_welcomed_once(server):
    owner, friend = server(), server()
    sign_in(owner, "g-owner", OWNER)
    assert owner.get("/api/settings").json()["welcomed"] is False
    owner.post("/api/settings/welcomed")
    assert owner.get("/api/settings").json()["welcomed"] is True
    owner.post("/api/accounts/invites", json={"email": "friend@example.com"})
    sign_in(friend, "g-friend", "friend@example.com")
    assert friend.get("/api/settings").json()["welcomed"] is False
    assert friend.post("/api/settings/welcomed").status_code == 204
    assert friend.get("/api/settings").json()["welcomed"] is True


def test_the_phone_app_stays_signed_in_with_its_own_key(server, monkeypatch):
    """The phone app sends its session as a header, not a cookie. It must work, and stand for nobody but that person."""
    from app.config import get_settings
    from app.core import common

    owner, friend, phone = server(), server(), server()
    sign_in(owner, "g-owner", OWNER)
    owner.post("/api/accounts/invites", json={"email": "friend@example.com"})
    sign_in(friend, "g-friend", "friend@example.com")
    phone.headers["Authorization"] = f"Bearer {friend.cookies['recall_session']}"
    me = phone.get("/api/settings").json()["account"]
    assert (me["email"], me["owner"]) == ("friend@example.com", False)

    friend.post("/api/auth/signout")
    assert phone.get("/api/items").status_code == 401

    # With no app token set, a made-up one must not pass for the owner.
    monkeypatch.setenv("HARBOUR_APP_TOKEN", "")
    get_settings.cache_clear()
    monkeypatch.setattr(common, "settings", get_settings())
    assert phone.get("/api/items").status_code == 401


def test_a_phone_waiting_for_a_sign_in_hears_that_it_failed(server):
    app, browser = server(), server()
    started = app.get("/api/auth/google", params={"poll": True}).json()
    state = parse_qs(urlparse(started["url"]).query)["state"][0]
    refused = browser.get("/api/integrations/gdrive/callback", params={"state": state, "code": "g-stranger:stranger@example.com"})
    assert refused.status_code == 400
    told = app.get("/api/auth/google/poll", params={"secret": started["poll"]}).json()
    assert told["ready"] is False and "invited" in told["error"]
    assert app.get("/api/items").status_code == 401


def test_a_session_in_use_lasts_and_one_left_alone_ends(server):
    from datetime import UTC, datetime, timedelta

    from app import accounts

    owner = server()
    sign_in(owner, "g-owner", OWNER)

    def unused_for(**gap):
        with accounts._db() as c:
            c.execute("UPDATE sessions SET last_used = ?",
                      ((datetime.now(UTC) - timedelta(**gap)).isoformat(timespec="seconds"),))

    unused_for(days=accounts.SESSION_DAYS - 1)
    assert owner.get("/api/items").status_code == 200
    with accounts._db() as c:
        used = datetime.fromisoformat(c.execute("SELECT last_used FROM sessions").fetchone()[0])
    assert datetime.now(UTC) - used < timedelta(minutes=1)
    unused_for(days=accounts.SESSION_DAYS + 1)
    assert owner.get("/api/items").status_code == 401


def test_each_persons_calendar_address_opens_only_their_calendar(server):
    owner, friend = server(), server()
    sign_in(owner, "g-owner", OWNER)
    owner.post("/api/accounts/invites", json={"email": "friend@example.com"})
    sign_in(friend, "g-friend", "friend@example.com")
    for who, task in ((owner, "Owner secret"), (friend, "Friend secret")):
        assert who.post("/api/tasks", json={"text": task, "due": "2099-01-01"}).status_code < 300
    urls = [urlparse(who.get("/api/reminders/feed").json()["url"]) for who in (owner, friend)]
    assert urls[0].query != urls[1].query
    calendar_app = server()
    mine, theirs = (calendar_app.get(f"{u.path}?{u.query}").text for u in urls)
    assert "Owner secret" in mine and "Friend secret" not in mine
    assert "Friend secret" in theirs and "Owner secret" not in theirs
    assert "owner-token" not in urls[0].query
    assert calendar_app.get(urls[0].path).status_code == 401
