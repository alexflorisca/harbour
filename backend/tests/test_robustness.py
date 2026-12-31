import io
import os
import sqlite3

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("robust"))
    os.environ.update(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="off",
                      HARBOUR_SEMANTIC="off")
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app
    init_db()
    return TestClient(app)


def stored_files() -> int:
    from app.config import get_settings

    return sum(1 for p in (get_settings().data_dir / "files").rglob("*") if p.is_file())


def test_a_job_whose_result_was_never_saved_is_put_back(client):
    from app import items, scheduler
    from app.jobs import queue
    from app.db import connect, transaction

    with transaction() as c:
        items.enqueue(c, "mail_poll", None, None)
        c.execute("UPDATE jobs SET status = 'running', attempts = 1 WHERE type = 'mail_poll'")
    assert not scheduler.queue_once("mail_poll")
    assert queue.release_orphans() == 1
    with connect() as c:
        assert c.execute("SELECT status FROM jobs WHERE type = 'mail_poll'").fetchone()[0] == "pending"


def test_a_job_being_worked_on_is_left_alone(client):
    from app import items, worker
    from app.jobs import queue, registry
    from app.db import connect, transaction

    seen = []
    registry.HANDLERS["probe"] = lambda item_id, payload: seen.append(queue.release_orphans())
    try:
        with transaction() as c:
            c.execute("DELETE FROM jobs")
            items.enqueue(c, "probe", None, None)
        assert worker.run_once()
    finally:
        del registry.HANDLERS["probe"]
    assert seen == [0]
    with connect() as c:
        assert c.execute("SELECT status FROM jobs WHERE type = 'probe'").fetchone()[0] == "done"


def test_a_locked_database_is_reported_as_locked(client, monkeypatch):
    from app import db

    holder = db._connect()
    holder.execute("BEGIN IMMEDIATE")
    try:
        waiting = db._connect()
        waiting.execute("PRAGMA busy_timeout = 50")
        monkeypatch.setattr(db, "_connect", lambda: waiting)
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            with db.transaction():
                pass
    finally:
        holder.execute("ROLLBACK")
        holder.close()


def test_a_repeat_code_with_a_trailing_newline_is_refused(client):
    assert client.post("/api/tasks", json={"text": "Water the plants", "repeat": "1d\n"}).status_code in (400, 422)
    assert client.get("/api/calendar.ics").status_code == 200


def test_a_token_with_accents_is_wrong_rather_than_an_error(client, monkeypatch):
    from app.core import common

    monkeypatch.setattr(common.settings, "app_token", "a-long-enough-secret-token")
    assert client.get("/api/items", headers={"Authorization": "Bearer é".encode()}).status_code == 401


def test_part_of_a_stored_file_can_be_asked_for(client):
    data = bytes(range(256)) * 40
    item_id = client.post("/api/upload", files=[("files", ("tone.wav", io.BytesIO(data), "audio/wav"))]).json()["ids"][0]
    url = client.get(f"/api/items/{item_id}").json()["files"][0]["url"]
    r = client.get(url, headers={"Range": "bytes=100-199"})
    assert r.status_code == 206 and r.content == data[100:200]
    assert client.get(url).content == data


def test_an_upload_that_cannot_be_recorded_leaves_no_file_behind(client, monkeypatch):
    from app import items

    before = stored_files()
    monkeypatch.setattr(items, "enqueue", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
    with pytest.raises(sqlite3.OperationalError):
        items.ingest_file("notes.txt", b"some text")
    assert stored_files() == before


def test_an_item_deleted_while_its_file_is_read_ends_quietly(client, monkeypatch):
    from app import items, worker
    from app.jobs import reading
    from app.db import connect, transaction

    with transaction() as c:
        c.execute("DELETE FROM jobs")
    item_id = items.ingest_file("gone.txt", b"text that is read too late")
    before = stored_files()
    real = reading.extract

    def extract_then_delete(*args, **kwargs):
        result = real(*args, **kwargs)
        result.searchable_pdf = b"%PDF-1.4 stand-in"
        with transaction() as c:
            c.execute("DELETE FROM items WHERE id = ?", (item_id,))
        return result

    monkeypatch.setattr(reading, "extract", extract_then_delete)
    assert worker.run_once()
    with connect() as c:
        assert c.execute("SELECT status, error FROM jobs WHERE type = 'process'").fetchone()["status"] == "done"
    assert stored_files() <= before


def test_export_leaves_out_a_file_missing_from_storage(client):
    import zipfile

    from app.db import connect
    from app.storage import get_storage

    item_id = client.post("/api/upload", files=[("files", ("lost.txt", io.BytesIO(b"lost"), "text/plain"))]).json()["ids"][0]
    with connect() as c:
        get_storage().delete(c.execute("SELECT storage_key FROM files WHERE item_id = ?", (item_id,)).fetchone()[0])
    z = zipfile.ZipFile(io.BytesIO(client.get("/api/export").content))
    assert z.testzip() is None
    assert not [n for n in z.namelist() if n.endswith("lost.txt")]
    assert "lost.txt" in z.read("Missing files.txt").decode()


def test_a_save_based_on_an_older_body_is_refused(client):
    note = client.post("/api/items", json={"body_html": "<p>one</p>"}).json()
    base = note["body_version"]
    elsewhere = client.patch(f"/api/items/{note['id']}", json={"body_html": "<p>two</p>", "base_version": base})
    assert elsewhere.status_code == 200
    stale = client.patch(f"/api/items/{note['id']}", json={"body_html": "<p>one, edited</p>", "base_version": base})
    assert stale.status_code == 409
    assert client.get(f"/api/items/{note['id']}").json()["body_html"] == "<p>two</p>"


def test_a_save_on_the_current_body_or_a_resent_save_goes_through(client):
    note = client.post("/api/items", json={"body_html": "<p>a</p>"}).json()
    base = note["body_version"]
    first = client.patch(f"/api/items/{note['id']}", json={"body_html": "<p>b</p>", "base_version": base})
    assert first.status_code == 200
    assert client.patch(f"/api/items/{note['id']}", json={"body_html": "<p>b</p>", "base_version": base}).status_code == 200
    nxt = client.patch(f"/api/items/{note['id']}", json={"body_html": "<p>c</p>", "base_version": first.json()["body_version"]})
    assert nxt.status_code == 200


def test_other_changes_do_not_change_the_body_version(client):
    note = client.post("/api/items", json={"body_html": "<p>x</p>"}).json()
    retitled = client.patch(f"/api/items/{note['id']}", json={"title": "New", "tags": ["t"]}).json()
    assert retitled["body_version"] == note["body_version"]


def test_a_full_rescan_asked_for_during_a_sync_still_happens(client):
    import json

    from app import scheduler
    from app.db import connect, transaction

    with transaction() as c:
        c.execute("DELETE FROM jobs WHERE type = 'drive_sync'")
    assert scheduler.queue_once("drive_sync", {"full": False})
    assert not scheduler.queue_once("drive_sync", {"full": False})
    assert scheduler.queue_once("drive_sync", {"full": True})
    with connect() as c:
        rows = c.execute("SELECT status, payload FROM jobs WHERE type = 'drive_sync'").fetchall()
    assert [json.loads(r["payload"]) for r in rows] == [{"full": True}]

    with transaction() as c:
        c.execute("UPDATE jobs SET status = 'running' WHERE type = 'drive_sync'")
    assert scheduler.queue_once("drive_sync", {"full": True})
    assert not scheduler.queue_once("drive_sync", {"full": False})
    with connect() as c:
        assert c.execute("SELECT count(*) FROM jobs WHERE type = 'drive_sync' AND status = 'pending'").fetchone()[0] == 1
    with transaction() as c:
        c.execute("DELETE FROM jobs WHERE type = 'drive_sync'")


def test_moving_a_reminder_onto_the_same_one_is_refused_cleanly(client):
    note = client.post("/api/items", json={"title": "Car"}).json()
    first = client.post(f"/api/items/{note['id']}/reminders", json={"due": "2030-01-01", "text": "MOT"})
    second = client.post(f"/api/items/{note['id']}/reminders", json={"due": "2030-02-01", "text": "MOT"})
    assert first.status_code < 300 and second.status_code < 300
    moved = client.patch(f"/api/reminders/{second.json()['id']}", json={"due": "2030-01-01"})
    assert moved.status_code == 409


def test_a_page_saved_twice_at_once_returns_the_saved_item(client, monkeypatch):
    from app import clipper, items
    from app.db import transaction

    def saved_meanwhile(url, *args, **kwargs):
        with transaction() as c:
            items.create_item(c, kind="note", title="First", source="web", source_ref=url)
        raise sqlite3.IntegrityError("UNIQUE constraint failed")

    monkeypatch.setattr(clipper, "_clip", saved_meanwhile)
    result = clipper.clip("https://example.com/race")
    assert result["existing"] and items.get_item(result["id"])["title"] == "First"


def test_an_append_never_overwrites_an_edit_made_in_between(client, monkeypatch):
    from app import items, mcp_server

    note = client.post("/api/items", json={"body_html": "<p>start</p>"}).json()
    real_get = items.get_item
    calls = []

    def edited_after_first_read(item_id):
        item = real_get(item_id)
        if not calls:
            calls.append(1)
            items.update_item(item_id, {"body_html": "<p>start</p><p>from the app</p>"})
        return item

    monkeypatch.setattr(items, "get_item", edited_after_first_read)
    mcp_server.append_to_note(note["id"], "appended")
    body = real_get(note["id"])["body_html"]
    assert "from the app" in body and "appended" in body


def test_a_failed_local_answer_raises_instead_of_hanging(client, monkeypatch):
    pytest.importorskip("torch")
    import threading

    from app import titles

    class Inputs(dict):
        def to(self, device):
            return self

    class Tokenizer:
        def apply_chat_template(self, *a, **k):
            return Inputs(input_ids=[[1]])

    class Model:
        def generate(self, **kwargs):
            raise RuntimeError("out of memory")

    monkeypatch.setattr(titles, "_load", lambda: (Tokenizer(), Model(), "cpu"))
    monkeypatch.setattr(titles, "_mlx_repo", lambda name: None)
    result = {}

    def ask():
        try:
            list(titles.generate_stream([{"role": "user", "content": "hi"}], 10))
        except RuntimeError as e:
            result["error"] = str(e)

    t = threading.Thread(target=ask, daemon=True)
    t.start()
    t.join(10)
    assert result == {"error": "out of memory"}
    assert titles._lock.acquire(timeout=1)
    titles._lock.release()


def test_a_job_that_keeps_taking_the_server_down_is_given_up(client):
    from app import items
    from app.db import connect, init_db, transaction

    item_id = items.ingest_file("huge.txt", b"text")
    with transaction() as c:
        c.execute("DELETE FROM jobs")
        items.enqueue(c, "process", item_id)
        items.enqueue(c, "mail_poll", None, None)
        c.execute("UPDATE jobs SET status = 'running', attempts = 3 WHERE type = 'process'")
        c.execute("UPDATE jobs SET status = 'running', attempts = 1 WHERE type = 'mail_poll'")
    init_db()
    with connect() as c:
        assert dict(c.execute("SELECT type, status FROM jobs").fetchall()) == {"process": "failed", "mail_poll": "pending"}
        assert c.execute("SELECT status FROM items WHERE id = ?", (item_id,)).fetchone()[0] == "failed"


def test_passing_failures_are_retried_later_and_others_are_not(client):
    from app.jobs.queue import transient

    assert transient(sqlite3.OperationalError("database is locked")) and transient(ConnectionResetError())
    assert not transient(sqlite3.OperationalError("no such table: x"))
    assert not transient(FileNotFoundError()) and not transient(ValueError("bad PDF"))


def test_one_unreadable_file_leaves_the_others_searchable(client, monkeypatch):
    from app import items, worker
    from app.jobs import reading
    from app.db import connect, transaction

    with transaction() as c:
        c.execute("DELETE FROM jobs")
    item_id = items.ingest_file("good.txt", b"the readable part")
    stored = items.put_file(item_id, "broken.pdf", b"not really a pdf", "application/pdf")
    with transaction() as c:
        items.record_file(c, stored, role="original")
    real = reading.extract

    def fails_on_pdf(data, filename, *args, **kwargs):
        if filename == "broken.pdf":
            raise ValueError("damaged PDF")
        return real(data, filename, *args, **kwargs)

    monkeypatch.setattr(reading, "extract", fails_on_pdf)
    assert worker.run_once()
    with connect() as c:
        row = c.execute("SELECT status, error, extracted_text FROM items WHERE id = ?", (item_id,)).fetchone()
    assert row["status"] == "ready" and "broken.pdf" in row["error"] and "readable part" in row["extracted_text"]


def test_a_stale_page_or_busy_database_gets_a_clear_answer(client):
    r = client.post("/api/items", json={"title": "Filed", "body_html": "<p>x</p>", "notebook_id": "gone"})
    assert r.status_code in (404, 409, 422) and "Internal" not in r.text


def test_a_damaged_pdf_is_refused_rather_than_failing(client):
    from app import items
    from app.db import connect

    item_id = items.ingest_file("broken.pdf", b"%PDF-1.4 this is not really a pdf")
    with connect() as c:
        file_id = c.execute("SELECT id FROM files WHERE item_id = ?", (item_id,)).fetchone()[0]
    r = client.get(f"/api/files/{file_id}/pages")
    assert r.status_code == 422 and "damaged" in r.json()["detail"]


def test_a_failed_model_load_isnt_retried_on_every_search(monkeypatch):
    from app import embeddings

    calls = []
    monkeypatch.setattr(embeddings, "_model", None)
    monkeypatch.setattr(embeddings, "_load_failed", None)
    monkeypatch.setattr(embeddings, "_load_model", lambda: calls.append(1) or (_ for _ in ()).throw(OSError("no model")))
    for _ in range(3):
        with pytest.raises(Exception):
            embeddings._load()
    assert calls == [1]


def test_an_upload_too_big_for_the_disk_is_refused_before_it_is_read(client, monkeypatch):
    from app import main

    monkeypatch.setattr(main.BodyLimit, "RESERVE", 10**18)
    r = client.post("/api/upload", files={"files": ("a.txt", b"some text", "text/plain")})
    assert r.status_code == 413 and "disk space" in r.json()["detail"]
    def chunks():
        yield b"--b\r\nContent-Disposition: form-data; name=\"files\"; filename=\"a.txt\"\r\n\r\nhi\r\n--b--\r\n"

    r = client.post("/api/upload", content=chunks(), headers={"Content-Type": "multipart/form-data; boundary=b"})
    assert r.status_code == 413
    monkeypatch.setattr(main.BodyLimit, "RESERVE", 0)
    assert client.post("/api/upload", files={"files": ("a.txt", b"some text", "text/plain")}).status_code < 300


def test_malformed_clip_addresses_are_refused_plainly(client):
    for url in ("http://[::1", "http://example.com:abc/", "http://a..b/", "http://" + "a" * 70 + ".com/"):
        assert client.post("/api/clip", json={"url": url}).status_code == 422, url


def test_out_of_range_numbers_and_dates_are_refused(client):
    assert client.post("/api/tasks", json={"text": "Far", "due": "9999-12-31"}).status_code == 400
    assert client.get("/api/jobs?limit=-1").status_code == 422


def test_renaming_a_missing_notebook_or_tag_is_a_404(client):
    assert client.patch("/api/notebooks/nope", json={"name": "X"}).status_code == 404
    assert client.patch("/api/tags/nope", json={"name": "X"}).status_code == 404


def test_a_damaged_zip_entry_is_skipped_and_the_rest_imported(client, monkeypatch):
    import zipfile

    from app import items
    from app.importers import bulk

    real = items.ingest_file
    monkeypatch.setattr(items, "ingest_file", lambda name, *a, **k: (_ for _ in ()).throw(ValueError("damaged"))
                        if name == "bad.pdf" else real(name, *a, **k))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("good.txt", "good text")
        z.writestr("bad.pdf", "%PDF broken")
        z.writestr("also good.txt", "more text")
    buf.seek(0)
    r = bulk.import_zip(buf)
    assert r["created"] == 2 and r["skipped"] == 1


def test_an_import_that_isnt_a_zip_is_refused_at_once(client):
    r = client.post("/api/import", files={"file": ("x.zip", b"hello", "application/zip")})
    assert r.status_code == 400


def test_a_save_still_succeeds_when_queueing_its_follow_up_fails(client, monkeypatch):
    from app import worker

    note = client.post("/api/items", json={"title": "T", "body_html": "<p>a</p>"}).json()
    monkeypatch.setattr(worker, "note_saved", lambda item: (_ for _ in ()).throw(RuntimeError("queue down")))
    assert client.patch(f"/api/items/{note['id']}", json={"body_html": "<p>b</p>"}).status_code == 200


def test_an_old_database_is_moved_to_larger_pages_and_keeps_its_data(tmp_path, monkeypatch):
    import sqlite3

    from app import db
    from app.config import get_settings

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("PRAGMA page_size = 4096")
    old.execute("CREATE TABLE t (x)")
    old.executemany("INSERT INTO t VALUES (?)", [("row %d" % i,) for i in range(1000)])
    old.commit()
    old.close()
    monkeypatch.setattr(type(get_settings()), "db_path", property(lambda self: path))
    conn = sqlite3.connect(path, isolation_level=None)
    db._repage(conn)
    assert conn.execute("PRAGMA page_size").fetchone()[0] == db.PAGE_SIZE
    assert conn.execute("SELECT count(*) FROM t").fetchone()[0] == 1000
    conn.close()


def test_whole_library_results_are_kept_until_the_library_changes(client, monkeypatch):
    from app import duplicates

    calls = []
    real = duplicates.find
    monkeypatch.setattr(duplicates, "find", lambda: calls.append(1) or real())
    client.get("/api/duplicates")
    client.get("/api/duplicates")
    assert len(calls) == 1
    note = client.post("/api/items", json={"title": "New", "body_html": "<p>x</p>"}).json()
    client.get("/api/duplicates")
    assert len(calls) == 2
    client.patch(f"/api/items/{note['id']}", json={"tags": ["a"]})
    client.get("/api/duplicates")
    assert len(calls) == 3


def test_export_reads_items_in_batches_and_keeps_them_all(client, monkeypatch):
    import json
    import zipfile

    from app import export

    monkeypatch.setattr(export, "EXPORT_BATCH", 2)
    made = [client.post("/api/items", json={"title": f"Batch {i}", "body_html": f"<p>{i}</p>"}).json()["id"]
            for i in range(5)]
    client.delete(f"/api/items/{made[2]}")
    z = zipfile.ZipFile(io.BytesIO(client.get("/api/export").content))
    exported = [i["id"] for i in json.loads(z.read("manifest.json"))["items"]]
    assert [i for i in exported if i in made] == [made[0], made[1], made[3], made[4]]



def test_the_export_streams_in_large_pieces_not_one_per_zip_write(client, monkeypatch):
    import zipfile

    from app import export

    monkeypatch.setattr(export, "STREAM_CHUNK", 4096)
    for i in range(60):
        client.post("/api/items", json={"title": f"Piece {i}", "body_html": f"<p>{i} {'words ' * 20}</p>"})
    pieces = list(export.stream_zip())
    assert len(pieces) > 1 and all(len(p) >= 4096 for p in pieces[:-1])
    names = zipfile.ZipFile(io.BytesIO(b"".join(pieces))).namelist()
    assert sum(n.startswith("Unfiled/Piece ") for n in names) == 60

def test_a_save_sent_again_changes_nothing(client):
    import time

    note = client.post("/api/items", json={"title": "Resent", "body_html": "<p>same words</p>"}).json()
    time.sleep(1.1)  # updated_at counts whole seconds
    again = client.patch(f"/api/items/{note['id']}", json={"body_html": "<p>same words</p>", "pinned": False}).json()
    assert again["updated_at"] == note["updated_at"]
    pinned = client.patch(f"/api/items/{note['id']}", json={"pinned": True}).json()
    assert pinned["pinned"] is True


def test_notebooks_tags_and_lists_sort_as_a_person_reads_them(client):
    names = ["Notebook 10", "notebook 2", "Zebra", "apple", "Ärzte"]
    for name in names:
        client.post("/api/notebooks", json={"name": name})
        client.post("/api/tasks", json={"text": "x", "list": name})
    item = client.post("/api/items", json={"title": "t", "body_html": "<p>x</p>"}).json()["id"]
    client.patch(f"/api/items/{item}", json={"tags": ["tag10", "tag2", "Beta", "alpha"]})

    expected = ["apple", "Ärzte", "notebook 2", "Notebook 10", "Zebra"]
    shown = [n["name"] for n in client.get("/api/notebooks").json()]
    assert [n for n in shown if n in names] == expected
    assert [t["name"] for t in client.get("/api/tasks/lists").json() if not t.get("shopping")] == expected
    tags = [t["name"].lower() for t in client.get("/api/tags").json()]
    assert [t for t in tags if t in {"tag10", "tag2", "beta", "alpha"}] == ["alpha", "beta", "tag2", "tag10"]


def test_old_failed_housekeeping_jobs_are_cleared_but_failed_items_stay(client):
    from datetime import UTC, datetime, timedelta

    from app import scheduler
    from app.db import kv_set, transaction

    old = (datetime.now(UTC) - timedelta(days=30)).isoformat(timespec="seconds")
    item = client.post("/api/items", json={"title": "t", "body_html": "<p>x</p>"}).json()["id"]
    with transaction() as c:
        for _ in range(3):
            c.execute("INSERT INTO jobs (type, status, created_at, updated_at) VALUES ('local_backup', 'failed', ?, ?)",
                      (old, old))
        c.execute("INSERT INTO jobs (type, item_id, status, created_at, updated_at) VALUES ('process', ?, 'failed', ?, ?)",
                  (item, old, old))
    kv_set("optimized_at", old)

    scheduler.tick()

    with transaction() as c:
        left = c.execute("SELECT type FROM jobs WHERE status = 'failed'").fetchall()
    assert [r[0] for r in left] == ["process"]


def test_markdown_and_text_files_in_an_import_become_notes_you_can_edit(client):
    import io
    import zipfile

    from app.importers import bulk

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        # Obsidian: front matter with tags, a checklist and a table.
        z.writestr("Vault/Garden.md", "---\ntitle: Garden plan\ntags:\n  - garden\n  - '#spring'\n---\n"
                   "- [ ] Buy tulips\n- [x] Dig the bed\n\n| Plant | Where |\n| --- | --- |\n| Tulip | Fence |\n")
        # Notion: page and folder names end with the page id, and the page opens with its title.
        z.writestr("Work 0123456789abcdef0123456789abcdef/Meeting notes 89abcdef0123456789abcdef01234567.md",
                   "# Meeting notes\n\nTalked about **launch**.\n")
        z.writestr("Scratch.txt", "First line\nsecond line\n\nNext paragraph")
        z.writestr("photo.bin", b"\x00\x01")
    buf.seek(0)
    assert bulk.import_zip(buf) == {"created": 4, "skipped": 0}

    listed = {i["title"]: i for i in client.get("/api/items", params={"limit": 50}).json()["items"]}
    garden = client.get(f"/api/items/{listed['Garden plan']['id']}").json()
    assert garden["kind"] == "note" and sorted(garden["tags"]) == ["garden", "spring"]
    assert 'data-type="taskItem"' in garden["body_html"] and "<table>" in garden["body_html"]

    meeting = client.get(f"/api/items/{listed['Meeting notes']['id']}").json()
    assert meeting["kind"] == "note" and "<strong>launch</strong>" in meeting["body_html"]
    assert "<h1>" not in meeting["body_html"]
    notebooks = {n["name"] for n in client.get("/api/notebooks").json()}
    assert "Work" in notebooks and "Vault" in notebooks

    scratch = client.get(f"/api/items/{listed['Scratch']['id']}").json()
    assert scratch["body_html"] == "<p>First line<br>second line</p><p>Next paragraph</p>"
    assert client.get("/api/items", params={"q": "tulips", "semantic": "false"}).json()["items"][0]["title"] == "Garden plan"

    # The same export again adds nothing.
    buf.seek(0)
    assert bulk.import_zip(buf) == {"created": 0, "skipped": 4}


def test_harbours_own_markdown_export_comes_back_with_its_tags_and_dates(client):
    import io
    import zipfile

    from app import export
    from app.importers import notes

    made = client.post("/api/items", json={"title": "Sunday roast", "body_html": "<p>Lamb, 2 hours</p>",
                                           "tags": ["meal plan", "family"]}).json()
    out = io.BytesIO()
    export.write_zip(out)
    client.delete(f"/api/items/{made['id']}")
    client.delete(f"/api/items/{made['id']}", params={"permanent": "true"})
    out.seek(0)
    with zipfile.ZipFile(out) as z:
        md = next(z.read(n) for n in z.namelist() if n.endswith("Sunday roast.md"))
    note = notes.text_note("Unfiled/Sunday roast.md", md)
    assert note.title == "Sunday roast" and sorted(note.tags) == ["family", "meal plan"]
    assert note.created_at == made["created_at"] and "<p>Lamb, 2 hours</p>" in note.body_html
    assert "<h1>" not in note.body_html and "manual" not in note.body_html


def test_an_uploaded_markdown_file_becomes_a_note(client):
    md = b"---\ntags: [recipes]\n---\n# Pancakes\n\n- [ ] Flour\n- [ ] Eggs\n"
    r = client.post("/api/upload", files={"files": ("pancakes.md", md, "text/markdown")}, data={"tags": "food"})
    item = client.get(f"/api/items/{r.json()['ids'][0]}").json()
    assert (item["kind"], item["title"], sorted(item["tags"])) == ("note", "Pancakes", ["food", "recipes"])
    assert item["body_html"].count('data-type="taskItem"') == 2


def test_wikilinks_between_imported_notes_become_links(client):
    import io
    import zipfile

    from app.importers import bulk

    existing = client.post("/api/items", json={"title": "Recipe box", "body_html": "<p>All of them</p>"}).json()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Vault/Daily/2026-11-30.md", "Planted bulbs, see [[Allotment|the allotment plan]] and [[Recipe box]]. "
                   "Not yet: [[Shed]]. `[[code]]`")
        z.writestr("Vault/Allotment.md", "---\ntitle: Allotment plan\n---\nBack to [[2026-11-30]].")
    buf.seek(0)
    assert bulk.import_zip(buf)["created"] == 2

    listed = {i["title"]: i["id"] for i in client.get("/api/items", params={"limit": 50}).json()["items"]}
    daily = client.get(f"/api/items/{listed['2026-11-30']}").json()
    assert f'<a href="/?item={listed["Allotment plan"]}">the allotment plan</a>' in daily["body_html"]
    assert f'<a href="/?item={existing["id"]}">Recipe box</a>' in daily["body_html"]
    assert "[[Shed]]" in daily["body_html"] and "<code>[[code]]</code>" in daily["body_html"]
    garden = client.get(f"/api/items/{listed['Allotment plan']}").json()
    assert f'/?item={listed["2026-11-30"]}' in garden["body_html"]
    assert listed["2026-11-30"] in {b["id"] for b in garden["backlinks"]}


def test_pictures_and_files_a_markdown_note_embeds_are_attached_to_it(client):
    import io
    import zipfile

    from app.importers import bulk

    png = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        # Notion: pictures in a folder named after the page, linked by relative path with spaces encoded.
        z.writestr("Trip abc/Trip 0123456789abcdef0123456789abcdef.md",
                   "# Trip\n\n![](Trip%200123456789abcdef0123456789abcdef/beach%20day.png)\n\n[Tickets](tickets.pdf)\n")
        z.writestr("Trip abc/Trip 0123456789abcdef0123456789abcdef/beach day.png", png)
        z.writestr("Trip abc/tickets.pdf", b"%PDF-1.4 tickets")
        # Obsidian: an embed by file name, kept in an attachments folder elsewhere in the vault.
        z.writestr("Vault/Bed.md", "The new bed ![[bed.png|300]] and ![[missing.png]]")
        z.writestr("Vault/attachments/bed.png", png)
        z.writestr("Vault/web.md", "![remote](https://example.com/x.png)")
    buf.seek(0)
    assert bulk.import_zip(buf) == {"created": 3, "skipped": 0}

    listed = {i["title"]: i["id"] for i in client.get("/api/items", params={"limit": 50}).json()["items"]}
    assert {"Trip", "Bed", "web"} <= set(listed) and "beach day" not in listed and "bed" not in listed
    trip = client.get(f"/api/items/{listed['Trip']}").json()
    names = {f["filename"]: f["id"] for f in trip["files"]}
    assert set(names) == {"beach day.png", "tickets.pdf"}
    assert f'src="/api/files/{names["beach day.png"]}/content"' in trip["body_html"]
    # A picture alone on its line isn't wrapped in a paragraph, which the editor would show as an empty line.
    assert "<p><img" not in trip["body_html"]
    assert f'href="/api/files/{names["tickets.pdf"]}/content"' in trip["body_html"]
    assert client.get(f"/api/files/{names['beach day.png']}/content").content == png

    bed = client.get(f"/api/items/{listed['Bed']}").json()
    (picture,) = bed["files"]
    assert f'src="/api/files/{picture["id"]}/content"' in bed["body_html"] and "![[missing.png]]" in bed["body_html"]
    assert 'src="https://example.com/x.png"' in client.get(f"/api/items/{listed['web']}").json()["body_html"]


def test_an_export_imports_back_as_the_same_notes(client):
    import io
    import zipfile

    from app import export
    from app.importers import bulk

    note = client.post("/api/items", json={"title": "Boiler manual notes", "body_html": "<p>Reset with the red button</p>",
                                           "tags": ["house"]}).json()
    client.post(f"/api/items/{note['id']}/attachments", files={"files": ("manual.pdf", b"%PDF-1.4 manual", "application/pdf")})
    out = io.BytesIO()
    export.write_zip(out)
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        kept = io.BytesIO()
        with zipfile.ZipFile(kept, "w") as k:
            for n in names:
                if n.endswith(("Boiler manual notes.md", "manual.pdf")) or n in ("manifest.json", "Missing files.txt"):
                    k.writestr(n, z.read(n))
    for permanent in ("false", "true"):
        client.delete(f"/api/items/{note['id']}", params={"permanent": permanent})
    kept.seek(0)
    assert bulk.import_zip(kept)["created"] == 1

    (back,) = [i for i in client.get("/api/items", params={"limit": 100}).json()["items"] if i["title"] == "Boiler manual notes"]
    back = client.get(f"/api/items/{back['id']}").json()
    assert back["tags"] == ["house"] and "Reset with the red button" in back["body_html"]
    assert [f["filename"] for f in back["files"]] == ["manual.pdf"]
    assert f'/api/files/{back["files"][0]["id"]}/content' in back["body_html"]


def test_markdown_keeps_tables_checklists_and_code_languages_both_ways():
    from app.markdown_io import to_html, to_markdown

    md = ("| Item | Cost |\n| --- | --- |\n| Bread | £2 |\n\n- [x] eggs\n- [ ] milk\n\n"
          "```python\nx = 1\n```")
    html = to_html(md)
    assert "<table>" in html and html.count('data-type="taskItem"') == 2 and 'class="language-python"' in html
    back = to_markdown(html, heading_style="ATX", bullets="-")
    assert "| Bread | £2 |" in back and "- [x] eggs" in back and "- [ ] milk" in back
    assert "```python\nx = 1\n```" in back


def test_a_table_row_reads_as_one_line_of_text():
    from app.items import html_to_text

    html = ("<table><tbody><tr><th><p>Item</p></th><th><p>Cost</p></th></tr>"
            "<tr><td><p>Bread</p></td><td><p>£2</p></td></tr></tbody></table><p>After</p>")
    assert html_to_text(html) == "Item Cost\nBread £2\nAfter"
    # Imported Markdown and Evernote notes have line breaks between the tags.
    imported = "<table>\n<tr>\n<th>Item</th>\n<th>Cost</th>\n</tr>\n<tr>\n<td>Bread</td>\n<td>£2</td>\n</tr>\n</table>"
    assert html_to_text(imported) == "Item Cost\nBread £2"


def test_notes_with_tables_get_their_text_again_once(client):
    from app.jobs import refresh
    from app.db import connect, kv_set, transaction

    made = client.post("/api/items", json={"title": "Fuel prices", "body_html":
                       "<table><tbody><tr><td><p>Diesel</p></td><td><p>142p</p></td></tr></tbody></table>"}).json()
    with transaction() as c:
        c.execute("UPDATE items SET body_text = 'Diesel\n 142p' WHERE id = ?", (made["id"],))
    kv_set("body_text_version", None)
    refresh.body_text_refresh(None, {})
    with connect() as c:
        assert c.execute("SELECT body_text FROM items WHERE id = ?", (made["id"],)).fetchone()[0] == "Diesel 142p"


def test_inline_hashtags_in_markdown_become_tags():
    from app.importers import notes

    md = (b"---\ntags: [recipes]\n---\n# Soup\nFiled under #Recipes and #food/winter.\n"
          b"See https://example.com/page#part, issue #42, `#code` and\n```\n#also_code\n```\nmid#word\n")
    note = notes.text_note("Soup.md", md)
    assert note.tags == ["recipes", "food/winter"]
    assert "#food/winter" in note.body_html


def test_google_keep_takeout_notes_become_notes_with_their_checklists_and_pictures(client):
    import io
    import json
    import zipfile

    from app.importers import bulk

    def keep(**fields):
        return json.dumps({"color": "DEFAULT", "isTrashed": False, "isPinned": False, "isArchived": False,
                           "textContent": "", "title": "", "userEditedTimestampUsec": 1765000000000000,
                           "createdTimestampUsec": 1764000000000000, **fields})

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Takeout/Keep/Seed swap.json", keep(
            title="Seed swap", textContent="Bring envelopes\n\nAsk Priya about beans",
            labels=[{"name": "Garden"}], attachments=[{"filePath": "1a2b.jpg", "mimetype": "image/jpeg"}],
            annotations=[{"url": "https://example.com/swap", "title": "Swap page", "source": "WEBLINK"}]))
        z.writestr("Takeout/Keep/Seed swap.html", "<html><body>copy</body></html>")
        z.writestr("Takeout/Keep/1a2b.jpg", b"\xff\xd8\xff\xe0 not really a jpeg")
        z.writestr("Takeout/Keep/Packing.json", keep(
            title="Packing", listContent=[{"text": "Passport", "isChecked": True}, {"text": "Charger", "isChecked": False}]))
        z.writestr("Takeout/Keep/Packing.html", "<html><body>copy</body></html>")
        z.writestr("Takeout/Keep/Old.json", keep(title="Old", textContent="gone", isTrashed=True))
        z.writestr("Takeout/Keep/Labels.txt", "Garden\n")
    buf.seek(0)
    assert bulk.import_zip(buf) == {"created": 2, "skipped": 0}

    def note(title):
        hit = next(i for i in client.get("/api/items", params={"q": title}).json()["items"] if i["title"] == title)
        return client.get(f"/api/items/{hit['id']}").json()

    seed = note("Seed swap")
    assert seed["kind"] == "note" and [t.lower() for t in seed["tags"]] == ["garden"] and seed["created_at"].startswith("2025-11-24")
    assert "<p>Ask Priya about beans</p>" in seed["body_html"] and 'href="https://example.com/swap"' in seed["body_html"]
    assert "/api/files/" in seed["body_html"] and "1a2b.jpg" not in seed["body_html"]
    packing = note("Packing")
    assert packing["body_html"].count('data-type="taskItem"') == 2 and 'data-checked="true"' in packing["body_html"]
    assert not [i for i in client.get("/api/items", params={"q": "copy"}).json()["items"] if i["title"].endswith(".html")]


def test_an_unknown_api_address_is_a_404_not_the_app_page(client):
    from app.main import FRONTEND_DIST

    r = client.get("/api/no-such-thing")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")
    if FRONTEND_DIST.exists():
        assert client.get("/tasks").headers["content-type"].startswith("text/html")


def test_a_youtube_video_in_a_note_reads_as_its_address_and_comes_back_as_the_video():
    from app.markdown_io import to_html, to_markdown, youtube_video

    html = to_html("Worth a watch:\n\nhttps://youtu.be/dQw4w9WgXcQ?t=90\n\nA channel https://www.youtube.com/@someone")
    assert html.count("data-youtube-video") == 1
    assert 'src="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?start=90"' in html
    # Only a video alone on its line is played in the note; within a sentence it stays a link.
    assert to_html("See https://youtu.be/dQw4w9WgXcQ for more").count("data-youtube-video") == 0
    # What the editor saves (extra attributes and all) exports as the video's own page.
    saved = ('<div data-youtube-video=""><iframe width="640" height="480" allowfullscreen="true" '
             'src="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?start=90&amp;rel=1"></iframe></div>')
    assert to_markdown(saved).strip("<>") == "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=90s"
    assert youtube_video("https://www.youtube.com/shorts/dQw4w9WgXcQ") == ("dQw4w9WgXcQ", 0)
    assert youtube_video("https://www.youtube.com/playlist?list=PL1") is None


def test_a_reminder_ticked_off_can_be_added_again(client):
    note = client.post("/api/items", json={"title": "Van"}).json()
    add = lambda: client.post(f"/api/items/{note['id']}/reminders", json={"due": "2030-01-01", "text": "MOT"}).json()
    client.patch(f"/api/reminders/{add()['id']}", json={"done": True})
    assert add()["done"] is False


def test_exported_files_keep_the_ending_that_opens_them():
    from app.export import file_name

    taken: set[str] = set()
    assert file_name("a.b/c scan.pdf", taken) == "a.b c scan.pdf"
    assert file_name("A.B c scan.pdf", taken) == "A.B c scan (2).pdf"
    assert file_name("x" * 200 + ".pdf", taken) == "x" * 80 + ".pdf"
    assert file_name("Letter no. 5 to the bank", taken) == "Letter no. 5 to the bank"
