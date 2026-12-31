"""What shows with a task when it's opened: who to ring, and the emails, files and notes that go with it."""

import pytest
from test_contacts import client, setup  # noqa: F401
from test_drive_and_trash import install  # noqa: F401
from test_task_about import inbox  # noqa: F401


def needs(client, text, **more):  # noqa: F811
    task = client.post("/api/tasks", json={"text": text, **more}).json()
    r = client.get(f"/api/tasks/{task['id']}/needs")
    assert r.status_code == 200, r.text
    return r.json()


def note(client, title, body="", **more):  # noqa: F811
    return client.post("/api/items", json={"title": title, "body_html": f"<p>{body}</p>", **more}).json()["id"]


def titles(rows):
    return [r["title"] for r in rows]


def sync():
    from app import gmail_index

    gmail_index.sync()


NOTHING = {"people": [], "organisations": [], "emails": [], "files": [], "notes": []}


def test_a_task_that_matches_nothing_clearly_has_nothing(inbox, client):  # noqa: F811
    note(client, "Milk frother manual")
    for text in ("Paint the shed", "Buy milk", "Plan next week", "Call them back"):
        assert needs(client, text) == NOTHING, text
    assert client.get("/api/tasks/nope/needs").status_code == 404


def test_the_emails_that_say_it_or_else_the_latest(inbox, client):  # noqa: F811
    got = needs(client, "Add Priya to Northwind")
    assert got["people"] == [{"id": "people/3", "name": "Priya Shah", "phones": []}]
    assert titles(got["emails"]) == ["Adding a driver"]
    assert got["emails"][0]["from"] == "Northwind Insurance" and "t-n2" in got["emails"][0]["link"]
    assert titles(needs(client, "Ring Northwind")["emails"]) == ["How did we do?", "Adding a driver", "Your policy renews soon"]


def test_someones_latest_emails_only_when_getting_in_touch(inbox, client):  # noqa: F811
    # One conversation each: the answer to an email isn't another.
    assert titles(needs(client, "Ring Dave Smith")["emails"]) == ["Boiler service", "Re: Boiler service"]
    got = needs(client, "Buy a present for Dave Jones")
    assert got["people"][0]["phones"] == ["07700 900123"] and got["emails"] == []


def test_the_conversation_it_was_made_from_comes_first(inbox, client):  # noqa: F811
    from app import gmail_index

    inbox("n5", "Your renewal price", "The renewal price.", thread="t-n5")
    sync()
    got = needs(client, "Check the Northwind renewal", link=gmail_index.web_link("t-n1"))
    assert titles(got["emails"]) == ["Your policy renews soon", "Your renewal price"]


def test_an_email_is_found_by_its_subject_when_nobody_is_named(inbox, client):  # noqa: F811
    inbox("p1", "Your passport application", "We have it.", sender="Post <post@passports.example>")
    sync()
    assert titles(needs(client, "Renew passport")["emails"]) == ["Your passport application"]


@pytest.mark.parametrize("said, sender, number", [
    ("Questions? Call us on 0808 157 0123.", None, "0808 157 0123"),
    ("Tel: +44 (0)20 7946 0123", None, "+44 (0)20 7946 0123"),
    ("Your reference is 0808 157 0123.", None, None),
    ("Call before 01 02 2027 to renew.", None, None),
    # Anyone can call themselves by its name.
    ("Call us on 0808 157 0999.", "Northwind <help@elsewhere.example>", None),
])
def test_the_number_an_organisation_gives(inbox, client, monkeypatch, said, sender, number):  # noqa: F811
    from app import task_needs
    from datetime import timedelta

    monkeypatch.setattr(task_needs, "_NUMBER_WITHIN", timedelta(days=36500))
    inbox("c1", "Contact us", said, **({"sender": sender} if sender else {}))
    sync()
    got = needs(client, "Ring Northwind")["organisations"]
    assert [(o["name"], o["phone"], o["email"]["title"]) for o in got] == ([("Northwind", number, "Contact us")] if number else [])


def test_the_number_saved_for_an_organisation_wins(inbox, client):  # noqa: F811
    client.post("/api/contacts/own", json={"name": "Northwind", "org": "", "phones": ["0113 496 0123"], "emails": []})
    assert needs(client, "Sort out Northwind bill")["organisations"] == [{"name": "Northwind", "phone": "0113 496 0123", "email": None}]
    # Named as someone to ring, it is there once.
    got = needs(client, "Ring Northwind")
    assert [p["name"] for p in got["people"]] + [o["name"] for o in got["organisations"]] == ["Northwind"]


def test_notes_and_files_about_the_organisation(inbox, client):  # noqa: F811
    policy = note(client, "Policy schedule", "Northwind car insurance. Northwind covers you. Call Northwind.")
    named = note(client, "Northwind login")
    note(client, "March statement", "Coffee 3.20. Northwind 41.00. Bread 1.10.")
    note(client, "Car wash", "Every month")
    assert [n["id"] for n in needs(client, "Renew the Northwind car insurance")["notes"]] == [policy, named]


def test_a_note_that_only_mentions_the_subject_stays_out(client):  # noqa: F811
    from app.db import transaction

    about = [note(client, "Allotment at Fernhill"), note(client, "Water rota", "Fernhill rota. Fernhill gate code. Meet at Fernhill.")]
    passing = note(client, "Diary", "A walk past Fernhill, then home.")
    with transaction() as c:
        c.execute("INSERT INTO entities (id, key, name, kind, created_at) VALUES ('fern', 'fernhill', 'Fernhill', 'place', '2026-01-01')")
        c.executemany("INSERT OR IGNORE INTO item_entities (item_id, entity_id) VALUES (?, 'fern')", [(i,) for i in (*about, passing)])
    assert {n["id"] for n in needs(client, "Pay the Fernhill allotment rent early")["notes"]} == set(about)


def test_one_thing_in_a_task_is_not_what_it_is_about(inbox, client):  # noqa: F811
    from app import entities
    from app.db import transaction

    wrong = [note(client, t, "Winter boots, shoes, garden, garden, garden.") for t in (
        "Yukon travel guide", "hen house winter", "shed in winter 2", "Garden party", "Botanic garden tickets", "Shoes to mend")]
    # Even when they are among what the library is known to be about.
    with transaction() as c:
        for name in ("Winter", "Garden"):
            entity, _ = entities._entity_id(c, "thing", name)
            c.executemany("INSERT OR IGNORE INTO item_entities (item_id, entity_id) VALUES (?, ?)", [(i, entity) for i in wrong])
    inbox("g1", "Your garden this winter", "Get your garden ready. Garden shoes, garden chairs.", sender="Garden <hello@garden.example>")
    inbox("g2", "Garden sale", "Everything for your garden.", sender="Garden <hello@garden.example>")
    sync()
    for text in ("Find some winter shoes", "Garden", "garden", "Sort the garden", "Paint the bench in the garden"):
        assert needs(client, text) == NOTHING, text
    assert needs(client, "Sweep the leaves off the garden path")["notes"] == []
    right = [note(client, "Garden plan"), note(client, "Winter shoes to try")]
    assert titles(needs(client, "Garden")["notes"]) == ["Garden plan"]
    assert [n["id"] for n in needs(client, "Find some winter shoes")["notes"]] == right[1:]


def test_an_everyday_word_in_a_long_task_needs_another_beside_it(client):  # noqa: F811
    from app import entities
    from app.db import transaction

    right = [note(client, "Morning practice: grounding and stretching"),
             note(client, "How the week goes", "Every morning I sit. A morning walk. In the morning, yoga.")]
    wrong = [note(client, "Morning train times", "Leaves at eight in the morning."), note(client, "Yoga mat receipt")]
    with transaction() as c:
        entity, _ = entities._entity_id(c, "org", "Morning")
        c.executemany("INSERT OR IGNORE INTO item_entities (item_id, entity_id) VALUES (?, ?)", [(i, entity) for i in (*right, *wrong)])
    got = needs(client, "Plan a morning routine and keep to it: ten minutes of yoga or stretching, then a short walk")
    assert {n["id"] for n in got["notes"]} == set(right)


def test_a_newsletter_must_say_it_in_its_subject(inbox, client):  # noqa: F811
    from app.db import transaction

    inbox("b1", "Northwind news", "Car insurance, home insurance, breakdown and more.")
    inbox("b2", "Breakdown cover from Northwind", "More inside.")
    sync()
    with transaction() as c:
        c.execute("UPDATE gmail_messages SET automated = 1 WHERE id IN ('b1', 'b2')")
    assert titles(needs(client, "Compare Northwind breakdown")["emails"]) == ["Breakdown cover from Northwind"]


def test_word_counts_from_a_larger_library_never_help_a_weak_match(client, monkeypatch):  # noqa: F811
    from app import records

    class Old:
        def get(self):
            return None, {"insurance": 900}

    monkeypatch.setattr(records, "vocabulary", Old)
    note(client, "Car wash")
    assert min(records.weights(["car", "insurance"]).values()) >= 1
    assert needs(client, "Renew car insurance")["notes"] == []


def test_notes_titled_like_the_task(client):  # noqa: F811
    plan = note(client, "Loft insulation quotes")
    note(client, "Loft party")
    assert titles(needs(client, "Compare loft insulation quotes")["notes"]) == ["Loft insulation quotes"]
    assert [n["id"] for n in needs(client, "Think it over", item_id=plan)["notes"]] == [plan]
    client.delete(f"/api/items/{plan}")
    assert needs(client, "Compare loft insulation quotes")["notes"] == []


def test_documents_that_came_with_the_emails(inbox, client):  # noqa: F811
    from app.db import transaction

    with transaction() as c:
        c.executemany("INSERT INTO gmail_attachments (message_id, part_id, filename, mime) VALUES (?, ?, ?, ?)", [
            ("n1", "1", "car_policy.pdf", "application/pdf"), ("n3", "1", "terms.pdf", "application/pdf"),
            ("n2", "1", "form.pdf", "application/pdf"), ("n3", "2", "logo.png", "image/png"), ("w1", "1", "plan.pdf", "application/pdf")])
    got = needs(client, "Check Northwind car cover")["files"]
    assert titles(got) == ["car_policy.pdf", "terms.pdf"] and "t-n1" in got[0]["link"]
