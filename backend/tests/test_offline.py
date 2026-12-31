"""What the apps keep on the device, for reading with no connection."""

from app import offline
from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401


def ask(client, have=None):
    return client.post("/api/offline/notes", json={"have": have or {}}).json()


def test_recent_notes_come_in_full_once(client):
    note = client.post("/api/items", json={"title": "Boiler", "body_html": "<p>Reset is the red button</p>"}).json()
    first = ask(client)
    got = {n["item"]["id"]: n for n in first["notes"]}
    assert got[note["id"]]["item"] == client.get(f"/api/items/{note['id']}").json()
    have = {i: n["version"] for i, n in got.items()}
    again = ask(client, have)
    assert again["notes"] == [] and again["ids"] == first["ids"] and not again["more"]


def test_a_changed_note_is_sent_again(client):
    note = client.post("/api/items", json={"title": "Boiler"}).json()
    have = {n["item"]["id"]: n["version"] for n in ask(client)["notes"]}
    # Tags don't change when a note was last edited, but the copy on the device is still out of date.
    client.patch(f"/api/items/{note['id']}", json={"tags": ["home"]})
    changed = ask(client, have)["notes"]
    assert [n["item"]["tags"] for n in changed] == [["home"]]
    client.delete(f"/api/items/{note['id']}")
    assert note["id"] not in ask(client, have)["ids"]


def test_an_old_pinned_note_is_kept(client, monkeypatch):
    monkeypatch.setattr(offline, "RECENT", 1)
    old = client.post("/api/items", json={"title": "Passport"}).json()
    client.patch(f"/api/items/{old['id']}", json={"pinned": True})
    for n in range(3):
        client.post("/api/items", json={"title": f"Newer {n}"})
    ids = ask(client)["ids"]
    assert old["id"] in ids and len(ids) <= 2


def test_many_notes_come_a_few_at_a_time(client, monkeypatch):
    monkeypatch.setattr(offline, "BATCH", 2)
    made = {client.post("/api/items", json={"title": f"Note {n}"}).json()["id"] for n in range(5)}
    have, more = {}, True
    while more:
        got = ask(client, have)
        assert len(got["notes"]) <= 2
        have |= {n["item"]["id"]: n["version"] for n in got["notes"]}
        more = got["more"]
    assert made <= set(have)


ID = "0123456789abcdef0123456789abcdef"


def test_things_made_offline_keep_their_id(client):
    note = client.post("/api/items", json={"id": ID, "title": "Written on a train"}).json()
    task = client.post("/api/tasks", json={"id": ID, "text": "Buy a ticket"}).json()
    reminder = client.post(f"/api/items/{ID}/reminders", json={"id": ID, "due": "2099-01-01", "text": "Renew"}).json()
    assert note["id"] == task["id"] == reminder["id"] == ID
    # Sent again under another key, they are still the same ones.
    assert client.post("/api/items", json={"id": ID, "title": "Again"}).json()["title"] == "Written on a train"
    assert client.post("/api/tasks", json={"id": ID, "text": "Again"}).json()["text"] == "Buy a ticket"
    again = client.post(f"/api/items/{ID}/reminders", json={"id": ID, "due": "2099-02-02", "text": "Again"})
    assert again.json()["text"] == "Renew"
    assert client.post("/api/items", json={"id": "../../etc"}).status_code == 422


def test_a_change_sent_twice_is_made_once(client):
    task = client.post("/api/tasks", json={"text": "Bins", "due": "2099-01-01", "repeat": "1w"}).json()
    key = {"Idempotency-Key": "tick-1"}
    first = client.patch(f"/api/tasks/{task['id']}", json={"done": True}, headers=key)
    second = client.patch(f"/api/tasks/{task['id']}", json={"done": True}, headers=key)
    assert first.status_code == second.status_code == 200 and first.json() == second.json()
    due = [t["due"] for t in client.get("/api/tasks").json() if t["text"] == "Bins"]
    assert due == ["2099-01-08"]
    client.patch(f"/api/tasks/{task['id']}", json={"done": True}, headers={"Idempotency-Key": "tick-2"})
    assert [t["due"] for t in client.get("/api/tasks").json() if t["text"] == "Bins"] == ["2099-01-15"]


def test_an_upload_sent_twice_is_kept_once(client):
    def send():
        return client.post("/api/upload", files={"files": ("a.txt", b"Meter reading 1234", "text/plain")},
                           headers={"Idempotency-Key": "up-1"})
    assert send().json() == send().json()
    assert len(client.get("/api/items").json()["items"]) == 1


def test_an_empty_answer_is_repeated_and_a_failure_is_not(client):
    task = client.post("/api/tasks", json={"text": "Bins"}).json()
    key = {"Idempotency-Key": "gone"}
    codes = [client.delete(f"/api/tasks/{task['id']}", headers=key).status_code for _ in range(2)]
    assert codes[0] == codes[1] < 300
    bad = [client.post("/api/tasks", json={"text": t}, headers={"Idempotency-Key": "x"}).status_code for t in ("", "Milk")]
    assert bad == [400, 201]


def test_a_change_still_being_made_is_not_started_again(client):
    import hashlib

    from app import once
    key = hashlib.sha256(b"POST /api/tasks slow").hexdigest()
    assert once._begin(key) is None
    r = client.post("/api/tasks", json={"text": "Milk"}, headers={"Idempotency-Key": "slow"})
    assert r.status_code == 503 and client.get("/api/tasks").json() == []
