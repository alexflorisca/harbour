"""Ask goes by the latest: it is told how old each source is, and finds a sender's later email."""

from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401

from app import ask


def test_sources_say_how_old_they_are(client):  # noqa: F811
    from app.db import transaction

    note = client.post("/api/items", json={"title": "Boiler cover price", "body_html": "<p>£48 a month</p>"}).json()["id"]
    with transaction() as c:
        c.execute("UPDATE items SET created_at = '2023-04-01T09:00:00+00:00', edited_at = NULL WHERE id = ?", (note,))
    said = lambda: ask._source_block(ask.gather_sources("boiler cover price")[0])  # noqa: E731
    assert "Saved: 2023-04-01\n" in said() and "Last edited" not in said()
    client.patch(f"/api/items/{note}", json={"body_html": "<p>£54 a month</p>"})
    assert "Saved: 2023-04-01\nLast edited: 20" in said()

    email = {"n": 1, "title": "Renewal", "kind": "document", "source": "gmail", "created_at": "2026-03-02T09:00:00+00:00",
             "notebook": None, "summary": None, "text": "£54"}
    assert "Type: email\nSent: 2026-03-02" in ask._source_block(email)


def test_a_later_email_from_the_same_sender_is_added():
    email = lambda id_, sender, day: {"id": id_, "email": {"from": sender}, "created_at": day}  # noqa: E731
    top = [email("old", "Northwind", "2024-01-01"), {"id": "note", "email": None, "created_at": "2025-01-01"}]
    rest = [email("mid", "Northwind", "2025-01-01"), email("new", "Northwind", "2026-01-01"), email("older", "Northwind", "2023-01-01"),
            email("other", "Contoso", "2026-06-01")]
    assert [s["id"] for s in ask._newer(top, rest)] == ["new"]
    assert ask._newer([*top, rest[1]], rest) == []
