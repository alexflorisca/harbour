"""Telling apart people who share a first name, across small made-up libraries."""

import re

import numpy as np
import pytest
from fastapi.testclient import TestClient

# What the stand-in model finds: every one of these written in the text.
LEXICON = {
    "PERSON": ["Dave Smith", "Dave Jones", "Dave", "Mum", "Mrs Patel"],
    "ORG": ["British Gas", "Oakfield School", "Howdens"],
    "THING": ["boiler", "school trip", "kitchen", "fair"],
}
# Two topics for the stand-in meaning vectors: a note leans to whichever words it has.
TOPICS = [("boiler", "gas", "radiator", "engineer", "warranty"), ("school", "term", "trip", "fair", "teacher")]

same_answer = {"reply": "UNSURE"}


def fake_generate(messages, max_new_tokens, model_name=None):
    text = messages[-1]["content"]
    if "same person" in messages[0]["content"]:
        reply = same_answer["reply"]
        return reply(text) if callable(reply) else reply
    found = []
    for kind, names in LEXICON.items():
        for name in names:
            if re.search(rf"\b{re.escape(name)}\b", text) and not any(name in f and name != f for _, f in found):
                found.append((kind, name))
    return "\n".join(f"{k}: {n}" for k, n in found) or "NONE"


def fake_vectors(item_ids):
    from app.db import connect

    out = {}
    with connect() as c:
        for i in item_ids:
            row = c.execute("SELECT title, body_text FROM items WHERE id = ?", (i,)).fetchone()
            if not row:  # a contact rather than a note
                continue
            text = f"{row['title']} {row['body_text']}".lower()
            v = np.array([sum(text.count(w) for w in words) for words in TOPICS], dtype=np.float32) + 0.05
            out[i] = v / np.linalg.norm(v)
    return out


@pytest.fixture
def client(tmp_path, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("HARBOUR_DATA_DIR", str(tmp_path))
    for k, v in dict(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="local",
                     HARBOUR_SEMANTIC="off").items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    from app import namesakes, titles
    from app.db import init_db
    from app.main import app

    monkeypatch.setattr(titles, "generate", fake_generate)
    monkeypatch.setattr(namesakes, "vectors", fake_vectors)
    same_answer["reply"] = "UNSURE"
    init_db()
    yield TestClient(app)
    get_settings.cache_clear()


def note(client, text, title=""):
    from app import entities

    item = client.post("/api/items", json={"title": title, "body_html": f"<p>{text}</p>"}).json()
    entities.scan_item(item["id"])
    return item["id"]


def people(client, first="Dave"):
    """Each person with this first name: their name, label and the items about them."""
    from app.db import connect

    with connect() as c:
        rows = c.execute("SELECT id, name FROM entities WHERE kind = 'person' AND (key = ? OR key LIKE ?)",
                         (first.lower(), first.lower() + " %")).fetchall()
    out = []
    for r in rows:
        page = client.get(f"/api/entities/{r['id']}").json()
        out.append((page["name"], page.get("label"), {i["id"] for i in page["items"]}))
    return out


def test_two_daves_in_different_worlds_are_kept_apart(client):
    gas = [note(client, "Dave from British Gas fixed the boiler."),
           note(client, "Dave at British Gas says the boiler warranty is fine."),
           note(client, "British Gas engineer Dave booked the boiler service.")]
    school = [note(client, "Dave at Oakfield School sent the term dates."),
              note(client, "Oakfield School: Dave is running the fair."),
              note(client, "Dave from Oakfield School asked about the school trip.")]
    found = sorted(people(client), key=lambda p: p[1] or "")
    assert [(p[1], p[2]) for p in found] == [("British Gas", set(gas)), ("Oakfield School", set(school))]


def test_one_dave_seen_in_two_places_stays_one_person(client):
    ids = [note(client, "Dave fixed the boiler on Saturday."),
           note(client, "Dave did the school run for us."),
           note(client, "Dinner with Mum and Dave on Sunday.")]
    assert [p[2] for p in people(client)] == [set(ids)]


def test_a_surname_turning_up_later_joins_the_earlier_notes(client):
    ids = [note(client, "Dave from British Gas fixed the boiler."),
           note(client, "British Gas: Dave says the boiler warranty is fine."),
           note(client, "Invoice from Dave Smith at British Gas for the boiler.")]
    assert people(client) == [("Dave Smith", None, set(ids))]


def test_a_full_name_and_first_name_in_one_note_are_one_person(client):
    a = note(client, "Dave Smith rang. Dave said the boiler is fine.")
    assert people(client) == [("Dave Smith", None, {a})]


def test_a_first_name_goes_to_the_full_name_whose_world_it_shares(client):
    smith = [note(client, "Dave Smith from British Gas fixed the boiler."),
             note(client, "British Gas invoice from Dave Smith.")]
    jones = [note(client, "Dave Jones from Oakfield School sent the term dates."),
             note(client, "Oakfield School fair run by Dave Jones.")]
    trip = note(client, "Dave says the Oakfield School trip is on Friday.")
    found = {p[0]: p[2] for p in people(client)}
    assert found == {"Dave Smith": set(smith), "Dave Jones": {*jones, trip}}


def test_meaning_alone_can_tell_two_daves_apart(client):
    # No company or place names: only what the notes are about.
    gas = [note(client, "Dave the engineer bled the radiator and checked the boiler gas pressure."),
           note(client, "Dave said the boiler warranty covers the radiator valves.")]
    school = note(client, "Dave the teacher says term ends Friday and the trip money is due.")
    found = sorted(p[2] for p in people(client))
    assert sorted([set(gas), {school}]) == found


def test_a_note_too_vague_to_place_is_left_unlinked(client):
    test_two_daves_in_different_worlds_are_kept_apart(client)
    vague = note(client, "Saw Dave today.")
    assert all(vague not in p[2] for p in people(client))


def test_the_model_settles_a_close_call(client):
    test_two_daves_in_different_worlds_are_kept_apart(client)
    same_answer["reply"] = "YES"
    # A yes for both groups settles nothing.
    torn = note(client, "Dave rang this afternoon about the plan we discussed last week.")
    assert all(torn not in p[2] for p in people(client))
    # Both the boiler and the school are mentioned, so neither Dave stands out on their own.
    same_answer["reply"] = lambda asked: "YES" if "British Gas" in asked.split("Note B:")[1] else "NO"
    both = note(client, "Dave mentioned British Gas and Oakfield School in the same breath.")
    assert sum(both in p[2] for p in people(client)) == 1


def test_tasks_find_the_right_dave(client):
    from app import entities

    test_two_daves_in_different_worlds_are_kept_apart(client)
    hits = entities.in_text("Ask Dave about the Oakfield School fair")
    daves = [e for e in hits if e["name"] == "Dave"]
    assert [d["label"] for d in daves] == ["Oakfield School"]
    assert not [e for e in entities.in_text("Call Dave back") if e["name"] == "Dave"]



def test_labels_follow_changes_to_what_is_linked(client):
    from app.db import connect

    test_two_daves_in_different_worlds_are_kept_apart(client)

    def labels():
        return sorted(e["label"] or "" for e in client.get("/api/entities").json() if e["name"] == "Dave")

    assert labels() == ["British Gas", "Oakfield School"]
    with connect() as c:
        c.execute("DELETE FROM item_entities WHERE entity_id = (SELECT id FROM entities WHERE name = 'British Gas')")
    assert labels() == ["Oakfield School", "boiler"]



def test_regrouping_everyone_only_redoes_names_whose_contacts_changed(client, monkeypatch):
    from app import entities, namesakes

    test_two_daves_in_different_worlds_are_kept_apart(client)
    real, ran = namesakes.regroup, []
    monkeypatch.setattr(namesakes, "regroup", lambda c, first: (ran.append(first), real(c, first)))
    entities.regroup_all()
    assert ran
    ran.clear()
    entities.regroup_all()
    assert not ran
    # Someone called Dave appears in the address book: only Dave is regrouped.
    monkeypatch.setattr(namesakes, "regroup", lambda c, first: ran.append(first))
    monkeypatch.setattr(entities.contacts, "by_first_name", lambda: {"dave": [{"id": "c1", "given": "Dave"}]})
    entities.regroup_all()
    assert ran == ["dave"]


def test_the_order_notes_were_written_in_does_not_matter(client):
    texts = ["Dave at Oakfield School sent the term dates.", "Dave from British Gas fixed the boiler.",
             "Oakfield School: Dave is running the fair.", "Dave at British Gas says the boiler warranty is fine.",
             "Dave from Oakfield School asked about the school trip.", "British Gas engineer Dave booked the boiler service."]
    ids = [note(client, t) for t in texts]
    found = sorted((p[1], p[2]) for p in people(client))
    assert found == [("British Gas", {ids[1], ids[3], ids[5]}), ("Oakfield School", {ids[0], ids[2], ids[4]})]


def test_a_first_name_goes_to_a_contact_no_note_has_named_yet(client, monkeypatch):
    from app import entities

    contact = {"id": "c1", "given": "Dave", "family": "Smith", "org": "British Gas", "source": "google",
               "emails": [], "sent": 0, "received": 0}
    stranger = {**contact, "id": "c2", "family": "Brown", "org": "Howdens"}
    monkeypatch.setattr(entities.contacts, "by_first_name", lambda: {"dave": [contact, stranger]})
    # British Gas is in many notes, so sharing it says too little to merge on, but still more than nothing.
    for month in range(12):
        note(client, f"British Gas bill number {month}.")
    rang = note(client, "Dave from British Gas rang.")
    assert people(client) == [("Dave Smith", None, {rang})]
    # Working it out again changes nothing.
    entities.regroup_all()
    assert people(client) == [("Dave Smith", None, {rang})]
