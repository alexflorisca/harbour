"""Who and what a task's words name, and the notes and files offered after an @."""

from test_contacts import client, note, setup  # noqa: F401
from test_drive_and_trash import install  # noqa: F401

SMITH, JONES = "/contacts?contact=people%2F1", "/contacts?contact=people%2F2"


def named(client, text, **more):  # noqa: F811
    made = client.post("/api/tasks", json={"text": text, **more}).json()
    task = next(t for t in client.get("/api/tasks").json() if t["id"] == made["id"])
    units = text.encode("utf-16-le")
    return [(units[2 * m["start"]:2 * m["end"]].decode("utf-16-le"), m["to"]) for m in task["mentions"]]


def titled(client, title):  # noqa: F811
    return "/?item=" + client.post("/api/items", json={"title": title, "body_html": "<p>x</p>"}).json()["id"]


def test_people_a_task_names(client):  # noqa: F811
    assert named(client, "Add Dave to the policy") == [("Dave", SMITH)]
    assert named(client, "🎂 Cake for @Dave Jones, then call Dave Smith") == [("@Dave Jones", JONES), ("Dave Smith", SMITH)]
    assert named(client, "ask (@dave) about it") == [("@dave", SMITH)]


def test_words_that_only_look_like_a_name(client):  # noqa: F811
    for text in ("Write to dave@example.com", "Read https://example.com/@dave", "Call Dave Unknown", "@ 5pm, email a@b"):
        assert named(client, text) == [], text


def test_notes_and_files_a_task_names(client):  # noqa: F811
    from app.db import connect, transaction

    boat = titled(client, "Boat trip: June")
    party = titled(client, "Dave's party")
    sheet = titled(client, "Budget 2026.xlsx").removeprefix("/?item=")
    with transaction() as c:
        c.execute("UPDATE items SET source = 'drive' WHERE id = ?", (sheet,))
        c.execute("INSERT INTO drive_files (id, name, mime, item_id) VALUES ('f1', 'Budget', "
                  "'application/vnd.google-apps.spreadsheet', ?)", (sheet,))
    google = "https://docs.google.com/spreadsheets/d/f1/edit"
    assert named(client, "Read @boat trip: june before Friday") == [("@boat trip: june", boat)]
    # The longer name wins, and without an @ a title is only words.
    assert named(client, "Plan @Dave's party with @Dave") == [("@Dave's party", party), ("@Dave", SMITH)]
    assert named(client, "Plan the boat trip: june") == []
    assert named(client, "Check (@Budget 2026.xlsx)") == [("@Budget 2026.xlsx", google)]
    with connect() as c:
        c.execute("UPDATE items SET trashed_at = '2026-01-01' WHERE id = ?", (sheet,))
    assert named(client, "Send @Budget 2026.xlsx") == []


def test_a_date_in_a_name_is_not_the_tasks(client):  # noqa: F811
    lunch = titled(client, "Lunch 12 June #plans")
    made = client.post("/api/tasks", json={"text": "Read @Lunch 12 June #plans with @Dave tomorrow", "quick": True}).json()
    from datetime import date, timedelta

    assert (made["text"], made["list"]) == ("Read @Lunch 12 June #plans with @Dave", None)
    assert made["due"] == (date.today() + timedelta(days=1)).isoformat()
    task = next(t for t in client.get("/api/tasks").json() if t["id"] == made["id"])
    assert [m["to"] for m in task["mentions"]] == [lunch, SMITH]


def test_what_is_offered(client):  # noqa: F811
    def offered(q, **more):
        return [(x["name"], x["to"]) for x in client.get("/api/mentions", params={"q": q, **more}).json()]

    boat = titled(client, "Boat trip")
    titled(client, "Reboating")
    assert offered("bo tr") == [("Boat trip", boat)]
    assert offered("boat trip on") == []
    assert offered('"') and offered("")
    # Emails only where a link to one is wanted.
    assert offered("boiler") == []
    assert offered("boiler", emails=True)
