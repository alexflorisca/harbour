import os
from datetime import date

import pytest
from fastapi.testclient import TestClient

REPLIES = {
    "boiler": "ORG: British Gas\nTHING: boiler\nPERSON: Dave",
    "warranty": "THING: boiler\nTHING: warranty\nPERSON: Dave Smith",
    "dinner": "PERSON: Sarah\nPLACE: Narnia\nORG: Dishoom",
    "kinder": "NONE",
    "flights": "PERSON: Priya",
}


def fake_generate(messages, max_new_tokens, model_name=None):
    text = messages[-1]["content"].lower()
    return next((reply for word, reply in REPLIES.items() if word in text), "NONE")


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("entities"))
    os.environ.update(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="local",
                      HARBOUR_SEMANTIC="off")
    get_settings.cache_clear()
    from app import titles
    from app.db import init_db
    from app.main import app

    real = titles.generate
    titles.generate = fake_generate
    init_db()
    yield TestClient(app)
    titles.generate = real
    os.environ["HARBOUR_AUTO_TITLES"] = "off"
    get_settings.cache_clear()


def note(client, title, text):
    item = client.post("/api/items", json={"title": title, "body_html": f"<p>{text}</p>"}).json()
    from app import entities

    entities.scan_item(item["id"])
    return item["id"]


def email(text):
    from app import items
    from app.db import transaction

    with transaction() as c:
        item_id = items.create_item(c, kind="document", title="Your engineer visit", body_html=f"<p>{text}</p>", source="gmail")
        items.reindex(c, item_id)
    return item_id


def about_the_boiler(client):
    """Two notes about the boiler and Dave."""
    return (note(client, "Boiler", "Called British Gas about the boiler. Dave is coming Tuesday."),
            note(client, "Warranty", "The boiler warranty runs to 2027. Dave Smith fitted it."))


def test_people_and_things_connect_items_without_any_tagging(client):
    from app import entities

    about_the_boiler(client)
    note(client, "Dinner", "Dinner with Sarah at Dishoom.")
    note(client, "Be kind", "Remember to be kinder to yourself.")

    # "Narnia" isn't in the text, so it was made up and is left out; "Dave" joins "Dave Smith".
    names = {e["name"]: e["count"] for e in client.get("/api/entities").json()}
    assert names == {"boiler": 2, "Dave": 2}
    assert "Narnia" not in {e["name"] for e in entities.listed()}



def test_a_page_gathers_items_emails_tasks_and_dates(client):
    about_the_boiler(client)
    boiler = next(e for e in client.get("/api/entities").json() if e["name"] == "boiler")
    mail = email("Your British Gas engineer will service the boiler on Tuesday.")
    client.post("/api/tasks", json={"text": "Bleed the boiler radiators"})
    client.post("/api/tasks", json={"text": "Book the boilermaker"})
    tagged = client.get(f"/api/entities/{boiler['id']}").json()["items"][0]["id"]
    client.post(f"/api/items/{tagged}/reminders", json={"due": date.today().isoformat(), "text": "Service due"})

    page = client.get(f"/api/entities/{boiler['id']}").json()
    assert len(page["items"]) == 2
    assert [m["id"] for m in page["mentions"]] == [mail]
    assert [t["text"] for t in page["tasks"]] == ["Bleed the boiler radiators"]
    assert [d["text"] for d in page["dates"]] == ["Service due"]
    assert [t["name"] for t in page["together"]] == ["Dave"]


def test_a_short_title_written_in_another_item_counts_as_a_mention(client):
    garden = client.post("/api/items", json={"title": "Garden plan", "body_html": "<p>Tulips by the fence</p>"}).json()
    other = client.post("/api/items", json={"title": "Weekend", "body_html": "<p>Look at the garden plan again</p>"}).json()
    got = client.get(f"/api/items/{garden['id']}/connections").json()
    assert [m["id"] for m in got["mentioned_in"]] == [other["id"]]


def test_mentioned_in_skips_placeholder_titles_and_stemmed_matches(client):
    client.post("/api/items", json={"title": "Newsletter", "body_html": "<p>Our new recipes this week</p>"})
    client.post("/api/items", json={"title": "Digest", "body_html": "<p>All the news: recipes galore</p>"})
    blank = client.post("/api/items", json={"title": "New recipe", "body_html": "<h2>Ingredients</h2>"}).json()
    assert client.get(f"/api/items/{blank['id']}/connections").json()["mentioned_in"] == []

    named = client.post("/api/items", json={"title": "Plum crumble", "body_html": "<p>x</p>"}).json()
    plain = client.post("/api/items", json={"title": "Pudding", "body_html": "<p>Made the plum crumble again</p>"}).json()
    client.post("/api/items", json={"title": "Fruit", "body_html": "<p>plums, crumbled biscuits</p>"})
    got = client.get(f"/api/items/{named['id']}/connections").json()["mentioned_in"]
    assert [m["id"] for m in got] == [plain["id"]]


def test_a_hidden_entity_stops_showing(client):
    about_the_boiler(client)
    dave = next(e for e in client.get("/api/entities").json() if e["name"] == "Dave")
    assert client.patch(f"/api/entities/{dave['id']}", json={"hidden": True}).status_code == 204
    assert "Dave" not in {e["name"] for e in client.get("/api/entities").json()}
    assert client.get(f"/api/entities/{dave['id']}").json()["hidden"] is True
    client.patch(f"/api/entities/{dave['id']}", json={"hidden": False})
    assert "Dave" in {e["name"] for e in client.get("/api/entities").json()}


def test_unchanged_items_are_not_read_again(client, monkeypatch):
    from app import entities, titles

    item_id = note(client, "Boiler again", "The boiler pressure dropped.")
    calls = []
    monkeypatch.setattr(titles, "generate", lambda *a, **k: calls.append(1) or "NONE")
    entities.scan_item(item_id)
    assert calls == []
    assert entities.backfill() == 0


def test_a_name_the_model_missed_is_still_linked_once_known(client):
    def count(name):
        return {e["name"]: e["count"] for e in client.get("/api/entities").json()}.get(name, 0)

    note(client, "Dinner", "Dinner with Sarah at Dishoom.")
    note(client, "Lunch", "Lunch with Sarah on Friday.")
    assert count("Sarah") == 2

    note(client, "Holiday", "Ask Priya about the holiday dates.")
    note(client, "Flights", "Booked the flights. Priya is coming too.")
    assert count("Priya") == 2


def test_new_notes_and_uploads_are_queued_and_read_once_their_text_is_ready(client):
    from app import worker
    from app.db import connect

    def pending(item_id):
        with connect() as c:
            return c.execute("SELECT run_after FROM jobs WHERE type = 'entities' AND item_id = ? AND status = 'pending'",
                             (item_id,)).fetchone()

    typed = client.post("/api/items", json={"title": "Engineer", "body_html": "<p>Dave rang about the boiler.</p>"}).json()
    assert pending(typed["id"])["run_after"]  # waits until typing has stopped

    upload = client.post("/api/upload", files={"files": ("invoice.txt", b"British Gas invoice for the boiler service.",
                                                         "text/plain")}).json()
    upload_id = upload["ids"][0]
    assert pending(upload_id)
    while worker.run_once():
        pass
    boiler = next(e for e in client.get("/api/entities").json() if e["name"] == "boiler")
    assert upload_id in {i["id"] for i in client.get(f"/api/entities/{boiler['id']}").json()["items"]}


def test_a_name_inside_a_web_address_is_not_a_mention():
    from app import entities

    known = [{"id": "g", "name": "Google", "kind": "org"}]
    assert entities.in_text("Read https://docs.google.com/document/d/1AbC and www.google.com", known) == []
    assert [e["id"] for e in entities.in_text("Ask Google about https://docs.google.com/x", known)] == ["g"]
