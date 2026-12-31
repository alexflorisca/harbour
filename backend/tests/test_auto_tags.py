"""Tags Harbour gives notes itself: from a fixed list, only when sure, and never in place of the person's own."""

import re

import pytest
from app import auto_tags
from app.db import transaction
from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401

LONG = " It goes on for long enough to be worth reading, with a few more words about how it all went on the day."


class FakeAI:
    """Tags a note with every tag named in its text; "maybe X" makes it unsure of X."""

    def __init__(self):
        self.asked: list[list[str]] = []
        self.declines: str | None = None
        self.list: list[dict] = []

    def ask_json(self, *, system, content, schema, **_kw):
        if "notes" not in schema["properties"]:
            self.listed_from = content
            return {"tags": self.list}
        notes = re.findall(r'<note n="(\d+)">\nNotebook: .*?\nTitle: (.*?)\n(.*?)\n</note>', content, re.S)
        self.asked.append([title for _, title, _ in notes])
        if self.declines and self.declines in content:
            return None
        names = schema["properties"]["notes"]["items"]["properties"]["tags"]["items"]["properties"]["tag"]["enum"]
        return {"notes": [{"n": int(n), "tags": [
            {"tag": t, "confidence": "unsure" if f"maybe {t}" in text else "sure"} for t in names if t in text]}
            for n, _, text in notes]}


@pytest.fixture
def ai(client, monkeypatch):  # noqa: F811
    fake = FakeAI()
    monkeypatch.setattr(auto_tags.ai, "available", lambda: True)
    monkeypatch.setattr(auto_tags.ai, "ask_json", fake.ask_json)
    return fake


def note(client, title, text, **more):  # noqa: F811
    return client.post("/api/items", json={"title": title, "body_html": f"<p>{text}{LONG}</p>", **more}).json()["id"]


def tags_on(client, item_id):  # noqa: F811
    return client.get(f"/api/items/{item_id}").json()["auto_tags"]


def start(*names):
    auto_tags.replace_list([(n, "") for n in names])
    auto_tags.set_on(True)


def read():
    """Everything waiting, as the job does over its turns."""
    while auto_tags.read_some():
        pass
    with transaction() as c:
        c.execute("DELETE FROM jobs WHERE type = 'auto_tags'")


def waiting_jobs() -> int:
    with transaction() as c:
        return c.execute("SELECT count(*) FROM jobs WHERE type = 'auto_tags' AND status = 'pending'").fetchone()[0]


def test_a_note_gets_only_the_tags_the_ai_is_sure_of(client, ai):  # noqa: F811
    trip = note(client, "Kandy", "The train through Sri Lanka, then maybe hiking.")
    plain = note(client, "Odds and ends", "Nothing in particular.")
    many = note(client, "All of it", "Sri Lanka, hiking, recipes and poetry.")
    start("Sri Lanka", "hiking", "poetry", "recipes")
    read()
    assert tags_on(client, trip) == ["Sri Lanka"]
    assert tags_on(client, plain) == []
    assert len(tags_on(client, many)) == 3
    assert client.get(f"/api/items/{trip}").json()["tags"] == []


def test_browsing_a_tag_finds_the_persons_own_and_harbours(client, ai):  # noqa: F811
    given = note(client, "Kandy", "The train through Sri Lanka.")
    own = note(client, "Tea", "A plantation.", tags=["sri lanka"])
    both = note(client, "Ella", "Nine arches, Sri Lanka.", tags=["sri lanka"])
    other = note(client, "Soup", "Leeks.")
    start("Sri Lanka")
    read()
    found = {i["id"] for i in client.get("/api/items", params={"tag": "Sri Lanka"}).json()["items"]}
    assert found == {given, own, both}
    assert {i["id"] for i in client.get("/api/items", params={"q": "-tag:sri-lanka"}).json()["items"]} >= {other}
    assert [(t["name"], t["count"]) for t in client.get("/api/tags").json()] == [("sri lanka", 3)]
    assert tags_on(client, both) == [], "it isn't shown twice"


def test_a_tag_taken_off_stays_off_and_an_edit_is_read_again(client, ai):  # noqa: F811
    trip = note(client, "Kandy", "The train through Sri Lanka.")
    start("Sri Lanka", "hiking")
    read()
    assert client.delete(f"/api/items/{trip}/auto-tags", params={"name": "Sri Lanka"}).status_code == 204
    assert tags_on(client, trip) == []
    client.patch(f"/api/items/{trip}", json={"body_html": f"<p>Sri Lanka again, and hiking.{LONG}</p>"})
    read()
    assert tags_on(client, trip) == ["hiking"]
    ai.asked.clear()
    client.patch(f"/api/items/{trip}", json={"pinned": True})
    read()
    assert ai.asked == [], "a note that says the same isn't read again"


def test_short_notes_and_ones_titled_as_secrets_are_never_sent(client, ai):  # noqa: F811
    client.post("/api/items", json={"title": "Sri Lanka", "body_html": "<p>Sri Lanka</p>"})
    note(client, "Bank PIN and password", "Sri Lanka 1234")
    note(client, "Kandy", "Sri Lanka")
    start("Sri Lanka")
    read()
    assert ai.asked == [["Kandy"]]


def test_one_note_the_ai_declines_does_not_cost_the_others_theirs(client, ai):  # noqa: F811
    notes = [note(client, f"Day {n}", "Sri Lanka" + (" forbidden" if n == 2 else "")) for n in range(5)]
    start("Sri Lanka")
    ai.declines = "forbidden"
    read()
    assert [tags_on(client, n) for n in notes] == [["Sri Lanka"], ["Sri Lanka"], [], ["Sri Lanka"], ["Sri Lanka"]]


def test_the_list_is_made_from_the_library_and_leaves_out_thin_tags(client, ai):  # noqa: F811
    trips = [note(client, f"Day {n}", "Sri Lanka and poetry") for n in range(12)]
    note(client, "Wifi password", "hunter2")
    ai.list = [{"tag": "Sri Lanka", "scope": "The trip.", "examples": [1, 2, 3, 4, 5]},
               {"tag": "poetry", "scope": "", "examples": [1, 2, 99]}]
    client.put("/api/auto-tags", json={"on": True})
    auto_tags.job(None, {})
    assert "Day 3" in ai.listed_from and "Wifi" not in ai.listed_from
    status = client.get("/api/auto-tags").json()
    assert [(t["name"], t["scope"], t["count"]) for t in status["tags"]] == [("Sri Lanka", "The trip.", 12)]
    assert status["waiting"] == 0 and tags_on(client, trips[0]) == ["Sri Lanka"]


def test_the_list_can_be_changed(client, ai):  # noqa: F811
    trip = note(client, "Kandy", "Sri Lanka and hiking.")
    start("Sri Lanka")
    read()
    added = client.post("/api/auto-tags", json={"name": " #hiking "}).json()
    read()
    assert tags_on(client, trip) == ["hiking", "Sri Lanka"]
    sri = next(t for t in added["tags"] if t["name"] == "Sri Lanka")
    client.delete(f"/api/auto-tags/{sri['id']}")
    assert tags_on(client, trip) == ["hiking"]
    assert client.post("/api/auto-tags", json={"name": " "}).status_code == 400


def test_turning_it_off_takes_the_tags_away_and_stops_reading(client, ai):  # noqa: F811
    trip = note(client, "Kandy", "Sri Lanka")
    start("Sri Lanka")
    read()
    client.put("/api/auto-tags", json={"on": False})
    assert tags_on(client, trip) == []
    with transaction() as c:
        c.execute("DELETE FROM jobs WHERE type = 'auto_tags'")
    note(client, "Ella", "Sri Lanka")
    assert waiting_jobs() == 0 and not auto_tags.queue_missing()
    client.put("/api/auto-tags", json={"on": True})
    note(client, "Galle", "Sri Lanka")
    assert waiting_jobs() == 1, "one job sees to every note"


def test_private_notes_are_only_read_by_an_ai_on_this_computer(client, ai, monkeypatch):  # noqa: F811
    statement = note(client, "Statement", "Sri Lanka spending. Sort code 12-34-56, account number 12345678.")
    # Past the part of a note that is sent.
    note(client, "Long", "Sri Lanka. " + "More about it. " * 400 + "Password: hunter22")
    note(client, "Kandy", "Sri Lanka")
    start("Sri Lanka")
    read()
    assert ai.asked == [["Kandy"]]
    monkeypatch.setattr(auto_tags.ai, "elsewhere", lambda: False)
    auto_tags.set_on(False)
    start("Sri Lanka")
    read()
    assert tags_on(client, statement) == ["Sri Lanka"]


def test_long_numbers_are_left_out_of_what_is_sent():
    assert auto_tags._without_numbers("Order 12345678, call 07700 900123, paid £1,250 in 2026") == "Order …, call …, paid £1,250 in 2026"


def test_an_edit_does_not_hold_up_the_notes_already_waiting(client, ai):  # noqa: F811
    note(client, "Kandy", "Sri Lanka")
    start("Sri Lanka")
    with transaction() as c:
        c.execute("DELETE FROM jobs WHERE type = 'auto_tags'")
        auto_tags.changed(c)
        assert c.execute("SELECT run_after FROM jobs WHERE type = 'auto_tags'").fetchone()[0], "an edit waits a while"
        auto_tags.queue(c)
        assert [r[0] for r in c.execute("SELECT run_after FROM jobs WHERE type = 'auto_tags'")] == [None]
