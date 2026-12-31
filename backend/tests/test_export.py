"""The export holds everything a library has, leaves out what it is asked to, and all comes back."""

import csv
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

DAY = "2026-12-25T09:00:00+00:00"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    import os

    os.environ |= {"HARBOUR_DATA_DIR": str(tmp_path_factory.mktemp("data")), "HARBOUR_AI": "off", "HARBOUR_APP_TOKEN": "",
                   "HARBOUR_STORAGE_BACKEND": "local", "HARBOUR_SEMANTIC": "off", "HARBOUR_AUTO_TITLES": "off"}
    from app.db import init_db
    from app.main import app, start_library, worker

    # Started by hand: the whole app can be started only once, which test_app.py does when it runs in the same process.
    init_db()
    start_library()
    worker.start()
    yield TestClient(app)
    worker.stop()


@pytest.fixture
def full(client):
    """A library with something of every kind."""
    from app.db import transaction
    from app.modules.mail.backend import drafts

    note = client.post("/api/items", json={"title": "Chickpea stew", "body_html": "<p>Simmer</p>"}).json()["id"]
    parent = client.post("/api/tasks", json={"text": "Plan the party", "list": "Home"}).json()["id"]
    client.post("/api/tasks", json={"text": 'Buy "fancy", crackers', "parent_id": parent})
    with transaction() as c:
        def add(table, **row):
            c.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", [*row.values()])

        add("journal_entries", id="e1", day="2026-12-24", text="A quiet zephyrine day", written_at=DAY)
        add("journal_files", id="f1", entry_id="e1", filename="walk.jpg", mime="image/jpeg", data=b"picture")
        add("fin_links", id="l1", aspsp="Test Bank", country="GB", session_id="secret-token", created_at=DAY)
        add("fin_accounts", id="a1", name="Everyday", balance=12345, link_id="l1", created_at=DAY)
        add("fin_transactions", id="t1", account_id="a1", external_id="x", day="2026-12-20", amount=-1205, currency="GBP",
            description="CAFÉ ZOË", payee="Café Zoë", category="eating_out", created_at=DAY)
        add("fin_goals", id="g1", name="Bike", target=50000, created_at=DAY)
        add("habits", id="h1", name="Stretch", created_at=DAY)
        add("habit_days", habit_id="h1", day="2026-12-23")
        add("plants", id="p1", name="Fern / tall", created_at=DAY, updated_at=DAY)
        add("meal_plan", id="m1", day="2026-12-26", item_id=note, created_at=DAY)
        add("calendar_trips", id="c1", title="Lisbon", first="2027-01-06", last="2027-01-09", created_at=DAY)
        add("mail_drafts", id="d1", to_people='[{"name": "Sam", "address": "sam@example.com"}]', subject="Supper",
            html="<p>Bring pudding</p>", created_at=DAY, updated_at=DAY)
        add("mail_draft_files", id="df1", draft_id="d1", name="menu.txt", added_at=DAY)
    path = drafts.file_path("d1", "df1")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"soup")
    return client


def export(client, *leave_out) -> dict[str, bytes]:
    r = client.get("/api/export", params={"leave_out": leave_out})
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return {n: z.read(n) for n in z.namelist()}


def rows(data: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def test_it_holds_everything(full):
    files = {n.removeprefix("Harbour data/"): data for n, data in export(full).items()}
    assert b"Simmer" in files["Unfiled/Chickpea stew.md"]
    tasks = {t["Task"]: t for t in rows(files["Tasks.csv"])}
    assert tasks['Buy "fancy", crackers']["Part of"] == "Plan the party" and tasks["Plan the party"]["Done"] == "no"
    entry = files["Journal/2026-12-24.md"].decode()
    assert "A quiet zephyrine day" in entry and "(2026-12-24%20files/walk.jpg)" in entry
    assert files["Journal/2026-12-24 files/walk.jpg"] == b"picture"
    assert rows(files["Money/Accounts.csv"])[0]["Balance"] == "123.45"
    payment = rows(files["Money/Payments.csv"])[0]
    assert (payment["Who"], payment["Amount"], payment["Category"]) == ("Café Zoë", "-12.05", "Eating out")
    assert rows(files["Money/Goals.csv"])[0]["Target"] == "500.00"
    assert rows(files["Habits/Days done.csv"]) == [{"Day": "2026-12-23", "Habit": "Stretch", "Only at": ""}]
    assert "Plants/Fern tall.md" in files
    assert rows(files["Meal plan.csv"])[0]["Recipe"] == "Chickpea stew"
    assert rows(files["Trips.csv"])[0]["First day"] == "2027-01-06"
    assert b"Bring pudding" in files["Unsent emails/Supper.md"] and b"sam@example.com" in files["Unsent emails/Supper.md"]
    assert files["Unsent emails/Supper files/menu.txt"] == b"soup"
    assert "Missing files.txt" not in files
    assert not any(b"secret-token" in data for data in files.values())


def test_every_part_can_be_left_out_alone(full):
    parts = full.get("/api/export/parts").json()
    assert [p["label"] for p in parts] == ["Notes and files", "Tasks", "Trips", "Meal plan", "Money", "Habits", "Journal",
                                           "Unsent emails", "Plants"]
    everything = set(export(full))
    gone = {p["id"]: everything - set(export(full, p["id"])) for p in parts}
    assert all(gone.values())
    assert sum(map(len, gone.values())) == len(everything - {"manifest.json"})


def test_a_journal_and_money_left_out_are_nowhere_in_it(full):
    files = export(full, "journal", "finance")
    assert not any(b"zephyrine" in data or b"Zo\xc3\xab" in data for data in files.values())
    assert json.loads(files["manifest.json"])["left_out"] == ["Money", "Journal"]


def test_asked_to_leave_out_something_unknown_it_refuses(full):
    assert full.get("/api/export", params={"leave_out": "jornal"}).status_code == 400


def test_only_what_there_is_can_be_chosen(client):
    assert [p["id"] for p in client.get("/api/export/parts").json()] == ["notes"]
    assert set(export(client)) == {"manifest.json"}


def test_a_part_that_fails_is_said_to_be_missing_and_the_rest_is_there(full, monkeypatch):
    from app.modules.plants.backend import plants

    def broken(plant_id):
        raise ValueError("broken")

    monkeypatch.setattr(plants, "photo", broken)
    files = export(full)
    assert b"Plants" in files["Missing files.txt"]
    assert "Harbour data/Tasks.csv" in files and "Harbour data/Unsent emails/Supper.md" in files


def test_a_notebook_of_the_same_name_keeps_its_own_folder(full):
    nb = full.post("/api/notebooks", json={"name": "Harbour data"}).json()["id"]
    full.post("/api/items", json={"title": "Mine", "body_html": "<p>x</p>", "notebook_id": nb})
    files = export(full)
    assert "Harbour data/Mine.md" in files and "Harbour data (2)/Tasks.csv" in files


# ---------- bringing it back ----------


def everything_in(c) -> dict[str, list]:
    """What every table an export covers says, leaving out where files are kept."""
    from app.export import every_part

    said = {}
    for table in {k.table for p in every_part() for k in p.tables}:
        rows = [{k: v for k, v in dict(r).items() if not k.endswith("_key")} for r in c.execute(f"SELECT * FROM {table}")]
        said[table] = sorted(rows, key=repr)
    for r in said["revisions"]:
        del r["id"]
    for r in said["fin_links"]:
        for k in ("session_id", "status", "last_error"):
            del r[k]
    return said


def said() -> dict[str, list]:
    from app.db import connect

    with connect() as c:
        return everything_in(c)


def empty(client):
    from app.config import get_settings
    from app.testing import empty_library

    empty_library(get_settings().db_path.parent)


def bring_back(data: bytes, run=None) -> dict:
    from app.importers import bulk

    return bulk.import_zip(io.BytesIO(data), run=run)


@pytest.fixture
def fuller(full):
    """And what there is around it: files, pictures, history, links, choices."""
    from app.db import connect, kv_set, transaction

    note = full.get("/api/items").json()["items"][0]["id"]
    nb = full.post("/api/notebooks", json={"name": "Kitchen"}).json()["id"]
    full.post("/api/notebooks", json={"name": "Empty one"})
    file = full.post(f"/api/items/{note}/attachments", files={"files": ("a.txt", b"attached", "text/plain")}).json()
    other = full.post("/api/items", json={
        "title": "About it", "body_html": f'<p>See <a href="/?item={note}">Chickpea stew</a></p>', "tags": ["food"], "notebook_id": nb}).json()["id"]
    full.patch(f"/api/items/{other}", json={"title": "All about it", "pinned": True, "icon": "🍲"})
    full.post(f"/api/items/{other}/reminders", json={"due": "2030-01-01", "text": "MOT"})
    repeating = full.post("/api/tasks", json={"text": "Look at @All about it", "repeat": "1w", "due": "2030-01-01"}).json()["id"]
    full.post("/api/tasks", json={"text": "From the note", "item_id": other})
    full.post("/api/plants", files={"photo": ("p.png", PNG, "image/png")}, data={"name": "Basil"})
    kv_set("finance_plan", '{"payday": 28}')
    kv_set("ai_key:claude", "secret-key")
    with transaction() as c:
        c.execute("INSERT INTO calendar_trip_items (trip_id, item_id, added_at) VALUES ('c1', ?, ?)", (note, DAY))
        c.execute("INSERT INTO saved_searches (id, name, query, created_at) VALUES ('s1', 'Food', '#food', ?)", (DAY,))
        c.execute("INSERT INTO mail_senders (address, box, updated_at) VALUES ('shop@example.com', 'feed', ?)", (DAY,))
        c.execute("INSERT INTO contacts (id, source, name, emails) VALUES ('own:1', 'own', 'Sam Reed', 'sam@example.com')")
        c.execute("INSERT INTO contacts (id, source, name) VALUES ('people/1', 'google', 'From Google')")
    settle()
    assert file and repeating
    with connect() as c:
        assert c.execute("SELECT count(*) FROM revisions").fetchone()[0]
    return full


def settle():
    import time

    from app.db import connect

    deadline = time.time() + 60
    while time.time() < deadline:
        with connect() as c:
            if not c.execute("SELECT 1 FROM jobs WHERE status IN ('pending', 'running') AND (type = 'process' OR type LIKE 'plant%')").fetchone():
                return
        time.sleep(0.05)
    raise AssertionError("still reading files")


def png() -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (8, 8), "green").save(out, "PNG")
    return out.getvalue()


PNG = png()


def test_everything_in_an_export_comes_back_as_it_was(fuller):
    before = said()
    before["contacts"] = [r for r in before["contacts"] if r["source"] == "own"]
    before["kv"] = [r for r in before["kv"] if r["key"] == "finance_plan"]
    data = fuller.get("/api/export").content
    assert b"secret-key" not in b"".join(export(fuller).values())
    empty(fuller)
    bring_back(data)
    after = said()
    after["kv"] = [r for r in after["kv"] if r["key"] == "finance_plan"]
    assert {t for t in before if not before[t]} <= {
        "auto_tags", "item_auto_tags", "auto_tag_reads", "dup_dismissed", "task_watch", "unrelated", "habit_parts", "fin_rules",
        "meal_shopping", "calendar_trip_left_out", "calendar_clear"}, "every other table has something to lose"
    for table in before:
        assert after[table] == before[table], table
    files = {n: d for n, d in export(fuller).items() if n != "manifest.json"}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert set(files) == set(z.namelist()) - {"manifest.json"}
        assert not {n for n, d in files.items() if not n.endswith(".jsonl") and z.read(n) != d}


def test_what_comes_back_can_be_found_and_opened(fuller):
    data = fuller.get("/api/export").content
    empty(fuller)
    bring_back(data)
    found = fuller.get("/api/items", params={"q": "about", "semantic": "false"}).json()["items"]
    assert [i["title"] for i in found] == ["All about it"]
    assert fuller.get("/api/items", params={"q": "zephyrine", "semantic": "false"}).json()["items"] == []
    note = next(i for i in fuller.get("/api/items").json()["items"] if i["title"] == "Chickpea stew")
    opened = fuller.get(f"/api/items/{note['id']}").json()
    assert [b["title"] for b in opened["backlinks"]] == ["All about it"]
    assert fuller.get(opened["files"][0]["url"]).content == b"attached"
    basil = next(p for p in fuller.get("/api/plants").json() if p["name"] == "Basil")
    assert fuller.get(basil["photo"]).status_code == 200


def test_brought_back_twice_or_where_it_came_from_changes_nothing(fuller):
    data = fuller.get("/api/export").content
    task = next(t for t in fuller.get("/api/tasks").json() if t["text"] == "Plan the party")
    fuller.patch(f"/api/tasks/{task['id']}", json={"text": "Plan the big party"})
    now = said()
    for _ in range(2):
        assert bring_back(data)["created"] == 0
        assert said() == now


def test_what_is_here_under_another_id_is_not_doubled(fuller):
    from app.db import transaction

    with transaction() as c:
        c.execute("UPDATE fin_accounts SET external_uid = 'bank:1'")
    data = fuller.get("/api/export").content
    empty(fuller)
    nb = fuller.post("/api/notebooks", json={"name": "kitchen"}).json()["id"]
    with transaction() as c:
        c.execute("INSERT INTO fin_accounts (id, name, external_uid, created_at) VALUES ('a9', 'Current', 'bank:1', ?)", (DAY,))
        c.execute("INSERT INTO fin_transactions (id, account_id, external_id, day, amount, currency, description, category, created_at) "
                  "VALUES ('t9', 'a9', 'x', '2026-12-20', -1205, 'GBP', 'CAFE', 'other', ?)", (DAY,))
    bring_back(data)
    now = said()
    assert [a["name"] for a in now["fin_accounts"]] == ["Current"] and [t["id"] for t in now["fin_transactions"]] == ["t9"]
    assert sorted(n["name"] for n in now["notebooks"] if n["name"].lower() == "kitchen") == ["kitchen"]
    assert next(i for i in now["items"] if i["title"] == "All about it")["notebook_id"] == nb


def test_parts_left_out_are_let_go_of_by_the_rest(fuller):
    data = fuller.get("/api/export", params={"leave_out": ["notes", "tasks"]}).content
    empty(fuller)
    bring_back(data)
    now = said()
    assert not now["items"] and not now["tasks"] and not now["meal_plan"] and not now["calendar_trip_items"]
    assert len(now["plants"]) == 2 and all(p["task_id"] is None for p in now["plants"])


def test_an_import_of_everything_says_what_came_and_can_be_undone(fuller):
    from app.importers import run as runs

    data = fuller.get("/api/export").content
    empty(fuller)
    run = runs.start("export.zip")
    bring_back(data, run)
    run.finish()
    shown = fuller.get("/api/imports").json()[0]
    assert shown["created"] == 2 and shown["also"]["Tasks"] == 5 and shown["also"]["Journal entries"] == 1
    fuller.patch(f"/api/tasks/{next(t['id'] for t in said()['tasks'] if t['text'] == 'Plan the party')}", json={"text": "Changed"})
    done = fuller.post(f"/api/imports/{run.id}/undo").json()
    now = said()
    assert fuller.get("/api/items").json()["items"] == [] and now["notebooks"] == []
    assert done["kept"] == 1 and [t["text"] for t in now["tasks"]] == ["Changed"]
    assert not any(now[t] for t in ("fin_links", "journal_entries", "journal_files", "fin_accounts", "fin_transactions", "habits", "habit_days",
                                    "plants", "calendar_trips", "mail_drafts", "contacts", "saved_searches"))


def test_undoing_keeps_what_was_added_to_since(fuller):
    from app.db import transaction
    from app.importers import run as runs

    data = fuller.get("/api/export").content
    empty(fuller)
    run = runs.start("export.zip")
    bring_back(data, run)
    run.finish()
    with transaction() as c:
        c.execute("INSERT INTO habit_days (habit_id, day) VALUES ('h1', '2026-12-25')")
        c.execute("INSERT INTO fin_transactions (id, account_id, external_id, day, amount, currency, description, category, created_at) "
                  "VALUES ('t2', 'a1', 'y', '2026-12-26', -100, 'GBP', 'New', 'other', ?)", (DAY,))
    fuller.post(f"/api/imports/{run.id}/undo")
    now = said()
    assert len(now["habit_days"]) == 2 and [t["id"] for t in now["fin_transactions"]] == ["t2"]


def test_cut_off_part_way_it_carries_on(fuller, monkeypatch):
    from app import portable
    from app.importers import run as runs

    data, before = fuller.get("/api/export").content, said()
    empty(fuller)
    run = runs.start("export.zip")
    real, saves = portable._Restoring._save, []

    def dies(self, kept, *args):
        saves.append(kept.table)
        if kept.table == "revisions":
            raise OSError("no space")
        real(self, kept, *args)

    monkeypatch.setattr(portable._Restoring, "_save", dies)
    with pytest.raises(OSError):
        bring_back(data, run)
    monkeypatch.undo()
    bring_back(data, runs.Run(run.id))
    now = said()
    for table in ("items", "files", "item_tags", "reminders", "revisions", "tasks", "journal_files"):
        assert now[table] == before[table], table


def test_a_zip_made_by_someone_else_cannot_reach_beyond_its_tables(client, tmp_path):
    from app.db import kv_get

    out, folder = io.BytesIO(), "Harbour data/For restoring"
    rows = {
        "notes.items": {"id": "../../evil", "kind": "note", "created_at": DAY, "updated_at": DAY},
        "notes.kv": {"key": "ai_provider", "value": "theirs"},
        "contacts.contacts": {"id": "people/9", "source": "google", "name": "Not theirs"},
        "mail.mail_drafts": {"id": "d9", "status": "sending", "token": "x", "created_at": DAY, "updated_at": DAY},
        "tasks.tasks": {"id": "t1", "text": "Tap me", "link": "javascript:alert(1)", "created_at": DAY, "updated_at": DAY},
        "x.jobs": {"id": 1, "type": "mail_send"},
    }
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("manifest.json", json.dumps({"version": 1, "items": [], "restore": folder}))
        for name, row in rows.items():
            z.writestr(f"{folder}/{name}.jsonl", json.dumps(row) + "\nnot json\n")
    bring_back(out.getvalue())
    now = said()
    assert not now["items"] and not now["contacts"] and kv_get("ai_provider") is None
    assert [(d["status"], d["token"]) for d in now["mail_drafts"]] == [("draft", "")]
    assert now["tasks"][0]["link"] is None


# ---------- what is on emails and Drive files, which stay in Google ----------

EMAIL, DRIVE = ("gmail", "m1"), ("drive", "d1")


@pytest.fixture
def leading(client):
    """An email and a Drive file with things on them, and things that lead to them."""
    from app import items
    from app.db import transaction

    with transaction() as c:
        email = items.create_item(c, kind="document", title="Your MOT", source="gmail", source_ref="m1")
        file = items.create_item(c, kind="document", title="Budget", title_is_auto=True, source="drive", source_ref="d1", tags=["house"])
        nb = items.ensure_notebook(c, "Home")
    client.post(f"/api/items/{email}/reminders", json={"due": "2030-01-01", "text": "Book the MOT"})
    client.patch(f"/api/items/{file}", json={"pinned": True, "notebook_id": nb, "title": "Our budget"})
    client.post("/api/tasks", json={"text": "Read the email", "item_id": email})
    client.post("/api/items", json={"title": "Plans", "body_html": f'<p><a href="/?item={file}">Budget</a></p>'})
    return client


def arrive(source: str, ref: str) -> str:
    from app import items
    from app.db import transaction

    with transaction() as c:
        return items.create_item(c, kind="document", title="As Google has it", title_is_auto=source == "drive", source=source, source_ref=ref)


def around() -> dict[str, list]:
    """What there is but for the emails and files themselves, which Google brings."""
    from app.db import connect

    now = said()
    now["items"] = sorted(((r["id"], r["pinned"], r["notebook_id"], r["source"]) for r in now["items"]))
    # Google has the title such a file had before.
    del now["revisions"]
    with connect() as c:
        now["links"] = [tuple(r) for r in c.execute("SELECT src, dst FROM links")]
        now["waiting"] = [tuple(r) for t in ("waiting_rows", "expected_items") for r in c.execute(f"SELECT * FROM {t}")]
    return now


def test_what_is_on_emails_and_drive_files_comes_back_when_google_brings_them(leading):
    from app.importers import run as runs

    before = around()
    data = leading.get("/api/export").content
    empty(leading)
    run = runs.start("export.zip")
    bring_back(data, run)
    bring_back(data)
    run.finish()
    assert said()["reminders"] == [] and len(said()["items"]) == 1
    # The reminder, the tag, and the task that leads to the email.
    assert leading.get("/api/imports").json()[0]["waiting"] >= 3
    # Exported again before Google is connected, none of it is lost.
    data = leading.get("/api/export").content
    empty(leading)
    bring_back(data)
    ids = {arrive(*EMAIL), arrive(*DRIVE)}
    assert around() == before and ids < {i[0] for i in before["items"]}
    assert next(i for i in said()["items"] if i["source"] == "drive")["title"] == "Our budget"
    assert leading.get("/api/items", params={"q": "tag:house"}).status_code == 200


def test_what_is_on_an_email_already_here_comes_back_to_it_and_can_be_undone(leading):
    from app.importers import run as runs

    data = leading.get("/api/export").content
    bring_back(data)
    empty(leading)
    email = arrive(*EMAIL)
    run = runs.start("export.zip")
    bring_back(data, run)
    run.finish()
    file = arrive(*DRIVE)
    now = said()
    assert [r["item_id"] for r in now["reminders"]] == [email] == [t["item_id"] for t in now["tasks"]]
    assert leading.get("/api/imports").json()[0]["also"]["Reminders on emails and files"] == 1
    assert leading.post(f"/api/imports/{run.id}/undo").json()["kept"] == 0
    now = said()
    assert not now["reminders"] and not now["tasks"] and not now["item_tags"]
    assert {i["id"] for i in now["items"] if not i["trashed_at"]} == {email, file}


def test_undone_before_google_brings_them_nothing_comes(leading):
    from app.importers import run as runs

    data = leading.get("/api/export").content
    empty(leading)
    run = runs.start("export.zip")
    bring_back(data, run)
    run.finish()
    leading.post(f"/api/imports/{run.id}/undo")
    arrive(*EMAIL)
    assert said()["reminders"] == []


def test_an_email_read_before_does_not_get_a_reminder_the_person_deleted(client, monkeypatch):
    import base64

    from app import gmail_index
    from app.db import transaction

    body = base64.urlsafe_b64encode(b"Your appointment is on 3 January 2030 at 15:00. Please pay by 5 January 2030.").decode()
    message = {"id": "m9", "threadId": "t9", "internalDate": "1890000000000", "payload": {
        "mimeType": "text/plain", "body": {"data": body}, "headers": [
            {"name": "Subject", "value": "Appointment confirmed: 3 January 2030 at 15:00"}, {"name": "From", "value": "Willow Yoga <hi@example.com>"}]}}

    def read_in():
        with transaction() as c:
            gmail_index.upsert(c, message)

    read_in()
    found = said()["reminders"]
    assert found
    for r in found:
        client.delete(f"/api/reminders/{r['id']}")
    data = client.get("/api/export").content
    empty(client)
    bring_back(data)
    read_in()
    assert said()["reminders"] == []
