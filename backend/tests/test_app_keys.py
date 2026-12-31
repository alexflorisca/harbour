"""Keys for small apps: what one opens, what it never does, and ending it."""

import re

import pytest

from app import app_keys
from tests.test_accounts import OWNER, server, sign_in  # noqa: F401


def with_key(server, key):  # noqa: F811
    app = server()
    app.headers["Authorization"] = f"Bearer {key}"
    return app


@pytest.fixture
def owner(server):  # noqa: F811
    client = server()
    sign_in(client, "g-owner", OWNER)
    return client


def test_a_key_adds_and_finds_until_it_is_ended(server, owner):  # noqa: F811
    key = owner.post("/api/keys", json={"name": "Raycast"}).json()["key"]
    app = with_key(server, key)
    task = app.post("/api/tasks", json={"text": "Water the tomatoes"}).json()
    assert task["id"] in {t["id"] for t in owner.get("/api/tasks").json()}
    assert app.patch(f"/api/tasks/{task['id']}", json={"done": True}).json()["done"] is True

    [listed] = owner.get("/api/keys").json()
    assert listed["name"] == "Raycast" and listed["last_used"] and key not in str(listed)
    assert owner.delete(f"/api/keys/{listed['id']}").status_code == 204
    assert app.get("/api/tasks").status_code == 401
    assert owner.get("/api/tasks").status_code == 200


def test_a_key_does_nothing_that_is_not_listed(server, owner):  # noqa: F811
    """Every route there is, tried with a key: only those in MAY get past it."""
    from fastapi.routing import APIRoute

    from app import main

    app = with_key(server, owner.post("/api/keys", json={"name": "Raycast"}).json()["key"])
    refused = set()
    for route in main.app.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/api"):
            continue
        for method in route.methods:
            path = re.sub(r"\{day\}", "2026-01-01", route.path)
            path = re.sub(r"\{\w+\}", "0", path)
            if not app_keys.may(method, path):
                assert app.request(method, path).status_code == 403, (method, path)
                refused.add((method, route.path))
    # What would hurt most, named, so that widening MAY by mistake shows here.
    assert {("POST", "/api/keys"), ("DELETE", "/api/items/{item_id}"), ("GET", "/api/settings"), ("GET", "/api/export"),
            ("GET", "/api/accounts"), ("GET", "/api/journal"), ("GET", "/api/finance"), ("DELETE", "/api/tasks/{task_id}"),
            ("POST", "/api/mail/threads/{thread_id}/reply"), ("POST", "/api/mail/drafts/{draft_id}/send"),
            ("PATCH", "/api/items/{item_id}")} <= refused
    assert app.get("/mcp/").status_code == 403


def test_what_a_key_may_do_is_all_there(server, owner):  # noqa: F811
    """Nothing in MAY has been renamed away."""
    from fastapi.routing import APIRoute

    from app import main

    there = [(m, re.sub(r"\{day\}", "2026-01-01", r.path)) for r in main.app.routes if isinstance(r, APIRoute) for m in r.methods]
    there = {(m, re.sub(r"\{\w+\}", "0", p)) for m, p in there}
    for method, allowed in app_keys.MAY.items():
        for one in allowed.pattern.split("|"):
            assert any(m == method and re.fullmatch(one, p) for m, p in there), (method, one)


def test_each_person_has_their_own_keys(server, owner):  # noqa: F811
    owner.post("/api/accounts/invites", json={"email": "friend@example.com"})
    friend = server()
    sign_in(friend, "g-friend", "friend@example.com")
    owner.post("/api/tasks", json={"text": "Mine"})
    app = with_key(server, friend.post("/api/keys", json={"name": "Raycast"}).json()["key"])
    assert app.get("/api/tasks").json() == []
    [theirs] = friend.get("/api/keys").json()
    assert owner.get("/api/keys").json() == []
    owner.delete(f"/api/keys/{theirs['id']}")
    assert app.get("/api/tasks").status_code == 200

    owner.delete("/api/accounts/users/g-friend")
    assert app.get("/api/tasks").status_code == 401


def test_the_owners_key_from_before_they_signed_in_is_still_theirs(server):  # noqa: F811
    agent = with_key(server, "owner-token-long-enough")
    key = agent.post("/api/keys", json={"name": "Raycast"}).json()["key"]
    owner = server()
    sign_in(owner, "g-owner", OWNER)
    assert [k["name"] for k in owner.get("/api/keys").json()] == ["Raycast"]
    assert with_key(server, key).get("/api/tasks").status_code == 200


def test_a_note_written_in_markdown_reads_back_the_same(server, owner):  # noqa: F811
    app = with_key(server, owner.post("/api/keys", json={"name": "Raycast"}).json()["key"])
    wrote = "Before we go:\n\n- [ ] passports\n- [x] tickets\n\n**Leave** by nine"
    note = app.post("/api/items", json={"title": "Trip", "markdown": wrote}).json()
    assert 'data-type="taskList"' in note["body_html"]
    read = app.get(f"/api/items/{note['id']}/markdown").json()
    assert read["title"] == "Trip"
    assert "[ ] passports" in read["markdown"] and "[x] tickets" in read["markdown"] and "**Leave** by nine" in read["markdown"]
    assert app.get("/api/keys/about").json()["modules_off"] == []


def test_an_answer_kept_as_a_note_loads_and_links_nothing_from_elsewhere(server, owner):  # noqa: F811
    wrote = ("![a](https://x.example/1) ![a][b] <img src='https://x.example/2'> [there](https://x.example/3) "
             "[here](/tasks) [odd](//x.example)\n\nhttps://x.example/4\n\nhttps://youtu.be/abcdefghijk\n\n"
             "- [ ] **pay**\n\n[b]: https://x.example/5")
    app = with_key(server, owner.post("/api/keys", json={"name": "Raycast"}).json()["key"])
    body = app.post("/api/items", json={"title": "Q", "markdown": wrote, "answer": True}).json()["body_html"]
    assert "<img" not in body and "youtube" not in body and body.count("<a ") == 1 and 'href="/tasks"' in body
    assert 'data-checked="false"' in body and "<strong>pay</strong>" in body and "there" in body
