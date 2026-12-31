"""What shows with a person when they're opened: the next events with them, tasks that name them and notes about them."""

from datetime import date, datetime, timedelta

import pytest
from test_contacts import client, note, setup  # noqa: F401
from test_drive_and_trash import install  # noqa: F401
from test_task_about import inbox  # noqa: F401


def event(id_, title, days, guests="", at="12:00", end="13:00"):
    from app.db import transaction

    day = (date.today() + timedelta(days=days)).isoformat()
    zone = datetime.now().astimezone().strftime("%z")
    with transaction() as c:
        c.execute("INSERT INTO calendar_events (id, title, start, end, guests) VALUES (?, ?, ?, ?, ?)",
                  (id_, title, f"{day}T{at}:00{zone}", f"{day}T{end}:00{zone}", guests))


def with_person(client, id_):  # noqa: F811
    r = client.get("/api/contacts/related", params={"id": id_})
    assert r.status_code == 200, r.text
    return r.json()


def titles(rows):
    return [r["title"] for r in rows]


SMITH, JONES = "people/1", "people/2"
SMITH_MAIL = "dave.smith@britishgas.co.uk"


def test_the_next_events_with_someone(client):  # noqa: F811
    event("gone", "Old survey", -2, SMITH_MAIL)
    for week in (1, 2, 3):
        event(f"weekly_{week}", "Catch-up", 7 * week, f"sam@example.org {SMITH_MAIL}")
    event("lunch", "Lunch with Dave", 3)
    event("term", "Tea with Dave", 4, "djones@oakfield.sch.uk")
    event("other", "Dentist", 1)
    got = with_person(client, SMITH)["events"]
    # Once each, soonest first. The Dave who is a guest is the one that event means.
    assert [(e["id"], e["title"]) for e in got] == [("lunch", "Lunch with Dave"), ("weekly_1", "Catch-up")]
    assert titles(with_person(client, JONES)["events"]) == ["Tea with Dave"]


def test_open_tasks_that_name_someone_or_came_from_their_email(client):  # noqa: F811
    from app import gmail_index, tasks
    from app.db import connect

    with connect() as c:
        email, thread = c.execute("SELECT item_id, thread_id FROM gmail_messages WHERE id = 'm1'").fetchone()
    tasks.add("Ring dave about the valve")
    tasks.add("Post the form", item_id=email)
    tasks.add("Book the visit", link=gmail_index.web_link(thread), link_title="Boiler")
    tasks.add("Read the page", link=f"https://example.com/{thread}")
    tasks.add("Ask Dave Jones for the dates")
    done = tasks.add("Thank Dave Smith")
    client.patch(f"/api/tasks/{done['id']}", json={"done": True})
    assert {t["text"] for t in with_person(client, SMITH)["tasks"]} == {
        "Ring dave about the valve", "Post the form", "Book the visit"}
    assert [t["text"] for t in with_person(client, JONES)["tasks"]] == ["Ask Dave Jones for the dates"]


def test_notes_about_someone_newest_first_with_more_said(client):  # noqa: F811
    ids = [note(client, f"Priya Shah had idea number {n}.") for n in range(4)]
    from app.db import transaction

    with transaction() as c:
        for n, id_ in enumerate(ids):
            c.execute("UPDATE items SET edited_at = ? WHERE id = ?", (f"2026-01-0{n + 1}T00:00:00+00:00", id_))
    got = with_person(client, "people/3")
    assert [n["id"] for n in got["notes"]] == ids[:0:-1] and got["more_notes"] is True
    client.delete(f"/api/items/{ids[3]}")
    got = with_person(client, "people/3")
    assert [n["id"] for n in got["notes"]] == ids[2::-1] and got["more_notes"] is False


def test_someone_with_nothing_and_someone_gone(client):  # noqa: F811
    nobody = {"events": [], "tasks": [], "notes": [], "more_notes": False}
    assert with_person(client, "people/3") == nobody
    assert with_person(client, "mail:stranger@example.net") == nobody
    assert client.get("/api/contacts/related", params={"id": "people/404"}).status_code == 404


def test_an_event_has_what_goes_with_its_guests_and_who_its_title_names(client):  # noqa: F811
    from app import related, tasks

    both = note(client, "We agreed the quote.", title="Dave Smith and Priya Shah")
    note(client, "She likes figs.", title="Priya Shah")
    tasks.add("Send Pri the photos")
    got = related.with_event("Lunch with Pri", [SMITH_MAIL], None, None)
    assert got["named"] == [{"id": "people/3", "name": "Priya Shah"}]
    assert got["notes"][0]["id"] == both and len(got["notes"]) == 2
    assert [t["text"] for t in got["tasks"]] == ["Send Pri the photos"]
    assert got["mail"] == {"addresses": [SMITH_MAIL], "between": 1}
    # The guest is the Dave meant, and isn't named again.
    assert related.with_event("Dave", ["djones@oakfield.sch.uk"], None, None)["named"] == []
    # The person's own other address isn't someone they're meeting.
    assert related.with_event("Admin", ["me@example.com"], None, None)["mail"] is None


def test_a_large_event_says_nothing_about_each_guest(client):  # noqa: F811
    from app import related, tasks

    tasks.add("Ring Dave")
    few = [f"p{n}@example.net" for n in range(4)]
    assert related.with_event("Review", few, None, None)["mail"] == {"addresses": few, "between": 2}
    got = related.with_event("All hands", [SMITH_MAIL, *(f"p{n}@example.net" for n in range(12))], None, None)
    assert (got["mail"], got["tasks"], got["notes"]) == (None, [], [])


def test_the_last_meetings_notes_come_first_on_the_next(client):  # noqa: F811
    from app import related
    from app.db import transaction

    about = note(client, "She rang.", title="Priya Shah")
    last = note(client, "We agreed the plan.")
    with transaction() as c:
        c.execute("UPDATE items SET source = 'meeting', source_ref = 'weekly_20270101@x' WHERE id = ?", (last,))
    got = related.with_event("Priya Shah", [], "weekly", None)
    assert [n["id"] for n in got["notes"]] == [last, about]
    assert [n["id"] for n in related.with_event("Priya Shah", [], "weekly", last)["notes"]] == [about]


DAY = "2025-12-10T09:00:00+00:00"


def named(title, guests=(), start=DAY, **more):
    from app import related

    return related.with_event(title, list(guests), None, None, start=start, **more)


def test_an_event_naming_an_organisation_has_what_it_wrote_around_then(inbox, client):  # noqa: F811
    from app import gmail_index, tasks

    tasks.add("Chase Northwind for the refund")
    tasks.add("Water the plants")
    inbox("n9", "Your engineer visit", "The engineer comes to service the boiler. Call us on 0808 157 0123.")
    gmail_index.sync()

    got = named("Northwind boiler service", event_id="visit")
    assert [e["title"] for e in got["emails"]] == ["Your engineer visit"]
    assert [(o["name"], o["phone"]) for o in got["organisations"]] == [("Northwind", "0808 157 0123")]
    assert titles_of(got["tasks"]) == ["Chase Northwind for the refund"]
    # A year on, those emails were about another visit.
    assert named("Northwind boiler service", start="2026-12-10")["emails"] == []
    # The guests' own email is there too.
    both = named("Northwind boiler service", [SMITH_MAIL])
    assert both["mail"] and both["emails"]

    client.post("/api/unrelated", json={"a": "event:visit", "b": "org:Northwind"})
    assert not named("Northwind boiler service", event_id="visit")["emails"]


def test_a_place_a_person_or_a_verb_in_a_title_isnt_an_organisation(inbox, client):  # noqa: F811
    from app import gmail_index

    for n, (name, domain) in enumerate([("Penvarra", "penvarra.example"), ("Set Up", "setup.example"), ("Quennel", "quennel.example"),
                                        ("Dental Care", "dentalcare.example"), ("Zoom", "zoom.example")]):
        inbox(f"o{n}", f"News {n}", f"{name} says hello. Your hygienist visit is on 10th December.", sender=f"{name} <hi@{domain}>")
        # Mentioned more than it writes, so its name alone doesn't say it's meant.
        for m in range(2):
            inbox(f"o{n}m{m}", f"Chat {n} {m}", f"I went by {name} again.", sender="Kim Roe <kim@gmail.com>")
    gmail_index.sync()
    for title in ("Weekend in Penvarra", "Dentist, 4 Quay Street, Penvarra", "Come set up the tent", "Zoom with everyone"):
        assert not named(title)["emails"], title
    for title in ("Call with Penvarra", "Penvarra", "Quennel Ash", "Dental Care hygienist"):
        assert named(title)["emails"], title
    # On another day, only what says the rest of the title is about it.
    for title in ("Call with Penvarra", "Lunch with Quennel Ash", "Oakfield Dental Care hygienist"):
        assert not named(title, start="2025-12-12")["emails"], title
    assert named("Dental Care hygienist", start="2025-12-12")["emails"]


def test_a_newsletter_has_to_say_it_in_its_subject(inbox, client):  # noqa: F811
    from app import gmail_index

    inbox("n11", "Our winter offers", "A boiler service for less. Unsubscribe here.")
    inbox("n12", "Your boiler service", "All you need to know. Unsubscribe here.")
    gmail_index.sync()
    assert titles(named("Northwind boiler service")["emails"]) == ["Your boiler service"]


@pytest.mark.parametrize("said", ["on 10 December", "Wed 10th of Dec", "December 10, 9am", "10/12/2025", "10.12.25", "2025-12-10"])
def test_a_day_is_known_however_it_is_written(said):
    from app.task_needs import _says_day

    assert _says_day(date(2025, 12, 10)).search(said) and not _says_day(date(2025, 12, 1)).search(said)


def test_the_users_own_workplace_says_nothing_about_an_event(inbox, client, monkeypatch):  # noqa: F811
    from app import contacts

    assert named("Northwind policy")["emails"]
    mine = contacts.my_addresses()
    monkeypatch.setattr(contacts, "my_addresses", lambda: mine | {"me@northwind.example"})
    assert not named("Northwind policy")["emails"]


def test_an_email_knows_what_was_made_from_it(inbox, client):  # noqa: F811
    from app import gmail_index, tasks
    from app.db import connect, transaction

    with connect() as c:
        item, thread = c.execute("SELECT item_id, thread_id FROM gmail_messages WHERE id = 'n2'").fetchone()
    link = gmail_index.web_link(thread, "")
    open_, done = tasks.add("Send the licence number", link=link), tasks.add("Ring them", link=link)
    tasks.add("Something else", link=gmail_index.web_link("another", ""))
    client.patch(f"/api/tasks/{done['id']}", json={"done": True})
    tasks.add("From its page", item_id=item)
    event("visit_20990101T090000Z", "Driver visit", 2)
    event("visit_20990108T090000Z", "Driver visit", 9)
    event("other", "Lunch", 2)
    receipt = client.post("/api/items", json={"title": "Northwind · £5", "body_html": "<p>x</p>"}).json()["id"]
    with transaction() as c:
        c.execute("UPDATE calendar_events SET made_from = ? WHERE id LIKE 'visit%'", (link,))
        c.execute("UPDATE items SET source = 'receipt', source_ref = 'n2' WHERE id = ?", (receipt,))
    made = client.get("/api/gmail/made", params={"thread": thread}).json()
    assert sorted(titles_of(made["tasks"])) == ["From its page", "Ring them", "Send the licence number"]
    assert [t["done"] for t in made["tasks"] if t["id"] == open_["id"]] == [False]
    assert [e["id"] for e in made["events"]] == ["visit_20990101T090000Z"] and titles(made["receipts"]) == ["Northwind · £5"]
    assert client.get("/api/gmail/made", params={"thread": "n3"}).json() == {"tasks": [], "events": [], "receipts": []}


def test_a_person_isnt_an_organisation(inbox, client):  # noqa: F811
    from app import gmail_index

    inbox("p1", "About Friday", "See you at the catch-up.", sender="Zofka Quill <zofka.quill@oakfield.example>")
    inbox("p2", "The hall", "It is free for the catch-up.", sender="Brix Tan <hall@oakfield.example>")
    gmail_index.sync()
    assert not named("Zofka Quill catch-up")["emails"]
    # Someone coming, whose address doesn't say so.
    assert named("Brix Tan catch-up")["emails"]
    assert not named("Brix Tan catch-up", ["hall@oakfield.example"])["emails"]


def test_the_user_isnt_someone_their_event_is_with(client, monkeypatch):  # noqa: F811
    from app import contacts, related

    assert related.with_event("Dave Smith and the bank", [], None, None)["named"]
    monkeypatch.setattr(contacts, "my_addresses", lambda: {SMITH_MAIL})
    got = related.with_event("Dave Smith and the bank", [], None, None)
    assert not got["named"] and got["mail"] is None


def test_the_users_own_name_brings_nothing(client, monkeypatch):  # noqa: F811
    """Their contact often has only old addresses, and their name can be down as a thing notes are about."""
    from app import contacts, related, tasks
    from app.db import transaction

    receipt = note(client, "Garden course with Dave Smith", title="Dave Smith · £12")
    theirs = note(client, "She likes figs.", title="Priya Shah")
    tasks.add("Ask Dave Smith's bank")
    with transaction() as c:
        c.execute("INSERT INTO entities (id, kind, name, key, created_at) VALUES ('me', 'thing', 'Dave Smith', 'dave smith', '2026')")
        c.executemany("INSERT INTO item_entities (item_id, entity_id) VALUES (?, 'me')", [(receipt,), (theirs,)])
        for n, name in enumerate(["Smith, Dave", "Smith, Dave", "You have won"]):
            c.execute("INSERT INTO gmail_addresses (message_id, role, address, name) VALUES (?, 'from', 'dave@home.example', ?)",
                      (f"m{n + 1}", name))
    monkeypatch.setattr(contacts, "my_addresses", lambda: {"dave@home.example"})
    got = related.with_event("Dave Smith and Priya Shah", [SMITH_MAIL], None, None)
    assert [p["name"] for p in got["named"]] == ["Priya Shah"] and got["tasks"] == []
    assert [n["id"] for n in got["notes"]] == [theirs] and got["mail"] is None
    # Their first name alone is them, not someone else with it.
    monkeypatch.setattr(contacts, "my_addresses", lambda: {"dave@home.example", SMITH_MAIL})
    assert related.with_event("Dave and Priya at the fair", [], None, None)["named"] == [{"id": "people/3", "name": "Priya Shah"}]
    assert [p["id"] for p in related.with_event("Dave Jones", [], None, None)["named"]] == [JONES]


def test_a_note_has_to_be_about_someone_not_only_mention_a_name(client):  # noqa: F811
    from app import related
    from app.db import transaction

    passing = note(client, "Priya baked. Priya sang. Priya left. Written by Priya Kapoor.", title="A long read")
    call = note(client, "She likes figs.", title="Call with Priya")
    other = note(client, "She writes books.", title="Priya Kapoor on writing")
    full = note(client, "Agreed with Priya Shah.", title="Quote")
    with transaction() as c:
        page = c.execute("SELECT id FROM entities WHERE key = 'priya shah'").fetchone()[0]
        c.executemany("INSERT OR IGNORE INTO item_entities (item_id, entity_id) VALUES (?, ?)",
                      [(i, page) for i in (passing, call, other, full)])
    assert {n["id"] for n in with_person(client, "people/3")["notes"]} == {call, full}
    assert {n["id"] for n in related.with_event("Priya", [], None, None)["notes"]} == {call}
    # Years later they are about something else.
    late = (date.today() + timedelta(days=800)).isoformat()
    assert related.with_event("Priya", [], None, None, start=late)["notes"] == []


def test_an_everyday_word_an_event_shares_brings_nothing(client):  # noqa: F811
    from app import related, tasks
    from app.db import transaction

    about = note(client, "The boiler is loud.", title="Boiler")
    with transaction() as c:
        c.execute("INSERT INTO entities (id, kind, name, key, created_at) VALUES ('b', 'thing', 'boiler', 'boiler', '2026')")
        c.execute("INSERT INTO item_entities (item_id, entity_id) VALUES (?, 'b')", (about,))
    tasks.add("Paint the boiler cupboard")
    got = related.with_event("Boiler", [], None, None)
    assert got["notes"] == [] and got["tasks"] == []


def titles_of(rows):
    return [r["text"] for r in rows]
