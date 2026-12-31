"""Names written for notes, files and people follow a new name, and nothing around them changes."""

import pytest
from test_contacts import GOOGLE, client, setup  # noqa: F401
from test_drive_and_trash import install  # noqa: F401


@pytest.fixture
def made(client):  # noqa: F811
    """Makes a note, returning its id."""
    return lambda title, body="<p>x</p>": client.post("/api/items", json={"title": title, "body_html": body}).json()["id"]


def add(client, text, **more):  # noqa: F811
    return client.post("/api/tasks", json={"text": text, **more}).json()["id"]


def task(client, task_id):  # noqa: F811
    """A task's words, and where the names in it lead."""
    t = next(t for t in client.get("/api/tasks", params={"done": True}).json() + client.get("/api/tasks").json() if t["id"] == task_id)
    return t["text"], [m["to"] for m in t["mentions"]]


def rename(client, item_id, title):  # noqa: F811
    assert client.patch(f"/api/items/{item_id}", json={"title": title}).status_code == 200


def body(client, item_id):  # noqa: F811
    return client.get(f"/api/items/{item_id}").json()["body_html"]


def link(item_id, words):
    return f'<a href="/?item={item_id}">{words}</a>'


def test_a_note_renamed(client, made):  # noqa: F811
    boat, plans = made("Boat"), made("Boat plans")
    t = add(client, "Boat: read @boat, then @Boat plans (@Boat). Not me@Boat")
    n = made("Weekend", f"<p>Boat, {link(boat, '@Boat')} {link(boat, '<b>Boat</b>')} {link(boat, 'the boat')} {link(plans, '@Boat plans')}</p>")
    rename(client, boat, "Ship & sail")
    assert task(client, t) == ("Boat: read @Ship & sail, then @Boat plans (@Ship & sail). Not me@Boat",
                               [f"/?item={x}" for x in (boat, plans, boat)])
    assert body(client, n) == (f"<p>Boat, {link(boat, '@Ship &amp; sail')} {link(boat, '<b>Ship &amp; sail</b>')} "
                               f"{link(boat, 'the boat')} {link(plans, '@Boat plans')}</p>")
    assert n in client.get("/api/items", params={"q": "sail"}).text
    # And again. Once the two have one name, it can't be told which is meant.
    rename(client, boat, "Raft")
    rename(client, plans, "Raft")
    assert task(client, t)[0] == "Boat: read @Raft, then @Raft (@Raft). Not me@Boat"
    rename(client, boat, "Ship")
    assert task(client, t)[0] == "Boat: read @Raft, then @Raft (@Raft). Not me@Boat"


def test_a_rename_is_not_an_edit(client, made):  # noqa: F811
    boat = made("Boat")
    n = made("Weekend", f"<p>{link(boat, '@Boat')}</p>")
    before = client.get(f"/api/items/{n}").json()
    rename(client, boat, "Ship")
    after = client.get(f"/api/items/{n}").json()
    assert after["updated_at"] == before["updated_at"]
    # A page open since before saves what it had, with more written.
    r = client.patch(f"/api/items/{n}", json={"body_html": f"<p>{link(boat, '@Boat')} soon</p>", "base_version": before["body_version"]})
    assert r.status_code == 200
    assert body(client, n) == f"<p>{link(boat, '@Ship')} soon</p>"
    # Once it was edited, an older page is behind again.
    r = client.patch(f"/api/items/{n}", json={"body_html": "<p>else</p>", "base_version": before["body_version"]})
    assert r.status_code == 409


def test_a_file_renamed_in_drive(client, made):  # noqa: F811
    from app import drive_index
    from app.db import transaction

    f = {"id": "f1", "name": "Budget.pdf", "mimeType": "application/pdf", "modifiedTime": "2026-01-01T00:00:00Z", "parents": ["root"]}
    with transaction() as c:
        drive_index.upsert(c, f)
    t = add(client, "Send @Budget on Friday")
    n = made("Money", '<p><a href="https://drive.google.com/file/d/f1/view">@Budget</a></p>')
    with transaction() as c:
        drive_index.upsert(c, {**f, "name": "Budget 2027.pdf"})
    text, (to,) = task(client, t)
    assert text == "Send @Budget 2027 on Friday" and "f1" in to
    assert "@Budget 2027</a>" in body(client, n)


def test_a_person_renamed(client, made, monkeypatch):  # noqa: F811
    from app import contacts, scheduler

    t = add(client, "Dave Smith: ask @Dave Smith, or @Dave")
    n = made("Heating", '<p><a href="/contacts?contact=people%2F1">@Dave Smith</a></p>')
    monkeypatch.setitem(GOOGLE[0], "names", [{"displayName": "Dave Smith-Lee", "givenName": "Dave", "familyName": "Smith-Lee"}])
    contacts.sync()
    scheduler.tick()
    # A first name alone is as it was written.
    assert task(client, t)[0] == "Dave Smith: ask @Dave Smith-Lee, or @Dave"
    assert "@Dave Smith-Lee</a>" in body(client, n)

    own = client.post("/api/contacts/own", json={"name": "Sarah Example", "emails": [], "phones": []}).json()
    t = add(client, "Ring @Sarah Example")
    client.put(f"/api/contacts/own/{own['id']}", json={"name": "Sarah Sample", "emails": [], "phones": []})
    assert task(client, t)[0] == "Ring @Sarah Sample"


def test_of_two_with_one_name_the_one_meant_stays(client, made):  # noqa: F811
    first = made("Boat")
    t = add(client, "Read @Boat")
    second = made("Boat")
    assert task(client, t)[1] == [f"/?item={first}"]
    rename(client, second, "Ship")
    assert task(client, t)[0] == "Read @Boat"
    client.patch(f"/api/tasks/{t}", json={"text": "Read @Boat today"})
    rename(client, first, "Raft")
    assert task(client, t) == ("Read @Raft today", [f"/?item={first}"])
    # In the trash, it is only words.
    client.delete(f"/api/items/{first}")
    assert task(client, t) == ("Read @Raft today", [])


def test_a_new_name_too_long_for_the_task_is_left(client, made):  # noqa: F811
    boat = made("Boat")
    t = add(client, "x" * 480 + " @Boat")
    rename(client, boat, "A much longer name for the boat")
    assert task(client, t)[0].endswith("x @Boat")


def test_repeating_and_deleted_tasks(client, made):  # noqa: F811
    from app.db import connect

    boat = made("Boat")
    t = add(client, "Clean @Boat", due="2026-01-01", repeat="1d")
    client.patch(f"/api/tasks/{t}", json={"done": True})
    rename(client, boat, "Ship")
    with connect() as c:
        assert {r["text"] for r in c.execute("SELECT text FROM tasks")} == {"Clean @Ship"}
        client.delete(f"/api/tasks/{t}")
        c.execute("DELETE FROM tasks")
        assert not c.execute("SELECT 1 FROM mention_links").fetchone()


def test_what_was_written_before_names_were_kept(client, made):  # noqa: F811
    from app import renames
    from app.db import transaction

    boat, one, _ = made("Boat"), made("Twice"), made("Twice")
    t = add(client, "Read @Boat and @Twice")
    n = made("Weekend", f"<p>{link(boat, 'Boat')}</p>")
    with transaction() as c:
        c.execute("DELETE FROM mention_links")
        c.execute("DELETE FROM mention_names")
    renames.record_all()
    rename(client, boat, "Ship")
    rename(client, one, "Once")
    # Which of two was meant isn't known, so that name stays.
    assert task(client, t)[0] == "Read @Ship and @Twice"
    assert body(client, n) == f"<p>{link(boat, 'Ship')}</p>"
