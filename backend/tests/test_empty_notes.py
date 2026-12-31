"""A note left with nothing in it is deleted, so New note followed by leaving doesn't pile up empty notes."""

from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401


def discard(client, item_id):
    return client.post(f"/api/items/{item_id}/discard-if-empty").json()["discarded"]


def test_an_empty_note_is_deleted(client):
    nb = client.post("/api/notebooks", json={"name": "Scratch"}).json()
    note = client.post("/api/items", json={"notebook_id": nb["id"], "tags": ["idea"]}).json()
    assert discard(client, note["id"])
    assert client.get(f"/api/items/{note['id']}").status_code == 404


def test_blank_lines_are_still_empty(client):
    note = client.post("/api/items", json={}).json()
    client.patch(f"/api/items/{note['id']}", json={"body_html": "<p></p><p>  </p><ul><li><p></p></li></ul>"})
    assert discard(client, note["id"])


def test_a_note_with_anything_in_it_stays(client):
    kept = [
        client.post("/api/items", json={"title": "Shopping"}).json(),
        client.post("/api/items", json={"body_html": "<p>milk</p>"}).json(),
        client.post("/api/items", json={"body_html": '<p><img src="/api/files/x/content"></p>'}).json(),
    ]
    pinned = client.post("/api/items", json={}).json()
    client.patch(f"/api/items/{pinned['id']}", json={"pinned": True})
    iconed = client.post("/api/items", json={}).json()
    client.patch(f"/api/items/{iconed['id']}", json={"icon": "🌱"})
    reminded = client.post("/api/items", json={}).json()
    client.post(f"/api/items/{reminded['id']}/reminders", json={"due": "2027-01-01", "text": "x"})
    for note in [*kept, pinned, iconed, reminded]:
        assert not discard(client, note["id"])
        assert client.get(f"/api/items/{note['id']}").status_code == 200


def test_a_trashed_or_missing_note_is_left_alone(client):
    note = client.post("/api/items", json={}).json()
    client.delete(f"/api/items/{note['id']}")
    assert not discard(client, note["id"])
    assert client.get(f"/api/items/{note['id']}").status_code == 200
    assert not discard(client, "0" * 32)


def test_a_receipt_left_blank_is_deleted_and_one_with_a_detail_stays(client):
    blank, paid = (client.post("/api/receipts").json()["id"] for _ in range(2))
    client.put(f"/api/items/{paid}/receipt", json={"paid_with": "Cash"})
    assert discard(client, blank)
    assert not discard(client, paid)


def test_only_a_template_s_own_name_counts_as_none(client):
    note = client.post("/api/items", json={"title": "New recipe"}).json()
    assert not discard(client, note["id"])


def test_only_what_is_in_the_trash_is_deleted_for_good(client):
    kept, gone = (client.post("/api/items", json={"title": t}).json()["id"] for t in ("Kept", "Gone"))
    client.delete(f"/api/items/{gone}")
    # Restored on another device since this one last looked.
    assert client.delete(f"/api/items/{kept}", params={"permanent": True}).status_code == 409
    done = client.post("/api/items/bulk", json={"ids": [kept, gone], "action": "delete"}).json()
    assert done == {"count": 1}
    assert client.get(f"/api/items/{kept}").status_code == 200 and client.get(f"/api/items/{gone}").status_code == 404


def test_clearing_a_long_note_keeps_what_was_in_it(client):
    note = client.post("/api/items", json={"title": "Plan", "body_html": "<p>First</p>"}).json()["id"]
    client.patch(f"/api/items/{note}", json={"body_html": "<p>Second</p>"})
    long = f"<p>{'Everything we agreed. ' * 20}</p>"
    client.patch(f"/api/items/{note}", json={"body_html": long})
    client.patch(f"/api/items/{note}", json={"body_html": "<p></p>"})
    [latest, *_] = client.get(f"/api/items/{note}/revisions").json()
    assert latest["preview"].startswith("Everything we agreed")


def test_ones_left_empty_when_the_app_was_closed_are_cleared_away_in_time(client):
    from datetime import UTC, datetime, timedelta

    from app import scheduler
    from app.db import transaction

    old, new, written, tagged = (client.post("/api/items", json=j).json()["id"] for j in (
        {}, {}, {"title": "Shed"}, {"tags": ["home"]}))
    client.patch(f"/api/items/{tagged}", json={"pinned": True})
    long_ago = (datetime.now(UTC) - timedelta(days=8)).isoformat(timespec="seconds")
    with transaction() as c:
        c.execute("UPDATE items SET created_at = ?, updated_at = ? WHERE id IN (?, ?, ?)", (long_ago, long_ago, old, written, tagged))
    scheduler._tidy()
    assert [client.get(f"/api/items/{i}").status_code for i in (old, new, written, tagged)] == [404, 200, 200, 200]
