"""Bringing notes over from other apps: made-up exports laid out as each app writes them, and what they become."""

import hashlib
import io
import json
import os
import tarfile
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.importers import bulk
from app.importers import run as runs
from app.importers.archive import Refused

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


def zipped(files: dict) -> io.BytesIO:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data.getvalue() if isinstance(data, io.BytesIO) else data)
    buf.seek(0)
    return buf


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("imports"))
    os.environ.update(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="off",
                      HARBOUR_SEMANTIC="off")
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app
    init_db()
    return TestClient(app)


@pytest.fixture
def library(client):
    """The library's notes by title, each in full."""

    def read(**params) -> dict:
        listed = client.get("/api/items", params={"limit": 200, **params}).json()["items"]
        return {i["title"]: client.get(f"/api/items/{i['id']}").json() for i in listed}

    return read


def link(note: dict, words: str) -> str:
    return f'<a href="/?item={note["id"]}">{words}</a>'


# ---------- Obsidian ----------


def test_an_obsidian_vault_reads_as_it_did_there(library):
    r = bulk.import_zip(zipped({
        "Vault/.obsidian/app.json": "{}",
        "Vault/Garden.md": (
            "---\naliases: [Allotment]\nauthor: Priya\ncssclasses: wide\ncreated: 2025-03-04\n---\n"
            "Shopping today:\n- [ ] seeds\n  - [x] beans\n- compost\n\nfirst line\nsecond line\n\n"
            "> [!warning] Mind the frost\n> Cover them\n\nThis is ==important== %%and this%% done ^a1b2c3\n\n"
            "![[bed.png|300]]\n\n![[Watering]]\n\n[[Manual.pdf|the manual]]\n\n`==code== [[Garden]]`"),
        "Vault/Daily/Watering.md": "See [[Allotment]], [[Garden#Beds|the beds]] and [[Daily/Watering]].",
        "Vault/Attachments/bed.png": PNG,
        "Vault/Attachments/Manual.pdf": b"%PDF-1.4",
        "Vault/Plan.canvas": "{}",
        "Vault/Sketch.excalidraw.md": "---\nexcalidraw-plugin: parsed\n---\n# Text Elements",
        "Vault/Untitled.md": "",
    }))
    assert r["created"] == 2
    notes = library()
    assert set(notes) == {"Garden", "Watering"}
    garden, watering = notes["Garden"], notes["Watering"]
    body = garden["body_html"]
    assert garden["notebook_name"] == "Vault" and watering["notebook_name"] == "Daily"
    assert garden["created_at"].startswith("2025-03-04")
    assert "<strong>Author:</strong> Priya" in body and "wide" not in body
    # A list straight under a line of text, ticks inside ticks, and a line that isn't one.
    assert body.count('data-type="taskItem"') == 2 and 'data-checked="true"' in body and "compost" in body
    assert "[ ]" not in body and "[x]" not in body
    assert "first line<br/>\nsecond line" in body
    assert "<blockquote>" in body and "<strong>Mind the frost</strong>" in body and "[!warning]" not in body
    assert "<strong>important</strong>" in body and "%%" not in body and "a1b2c3" not in body
    assert "<code>==code== [[Garden]]</code>" in body
    files = {f["filename"]: f["id"] for f in garden["files"]}
    assert f'<img alt="bed.png" src="/api/files/{files["bed.png"]}/content"/>' in body
    assert f'href="/api/files/{files["Manual.pdf"]}/content">the manual</a>' in body
    assert link(watering, "Watering") in body
    assert link(garden, "Allotment") in watering["body_html"] and link(garden, "the beds") in watering["body_html"]
    assert garden["id"] in {b["id"] for b in watering["backlinks"]}


def test_links_between_markdown_files_lead_to_the_notes(library):
    bulk.import_zip(zipped({
        "Notes/One.md": "[two](Sub%20folder/Two.md), [part](Sub%20folder/Two.md#part), [gone](Missing.md), [web](https://example.com/a.md)\n\n"
                        "![a picture](nowhere.png)",
        "Notes/Sub folder/Two.md": "![](my picture (1).png) back to [one](../One.md)",
        "Notes/Sub folder/my picture (1).png": PNG,
    }))
    one, two = library()["One"], library()["Two"]
    assert link(two, "two") in one["body_html"] and link(two, "part") in one["body_html"]
    # What leads nowhere here is left as words, not as a link that opens nothing.
    assert ", gone, " in one["body_html"] and 'href="https://example.com/a.md"' in one["body_html"]
    assert "a picture" in one["body_html"] and "<img" not in one["body_html"]
    assert link(one, "one") in two["body_html"]


def test_accents_in_names_survive_the_macs_own_zip(library):
    # Compress in Finder writes UTF-8 names without the flag that says so, with each accent apart from its letter.
    buf = zipped({"Vault/Cafe\u0301.md": "![[cre\u0300me.png]]", "Vault/cre\u0300me.png": PNG, "Vault/Menu.md": "[[Caf\u00e9]]"})
    raw = bytearray(buf.getvalue())
    for sig, at in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        i = raw.find(sig)
        while i >= 0:
            raw[i + at + 1] &= ~0x08
            i = raw.find(sig, i + 4)
    bulk.import_zip(io.BytesIO(bytes(raw)))
    notes = library()
    assert set(notes) == {"Caf\u00e9", "Menu"}
    assert "/api/files/" in notes["Caf\u00e9"]["body_html"] and link(notes["Caf\u00e9"], "Caf\u00e9") in notes["Menu"]["body_html"]


def test_a_note_without_a_date_takes_its_files(library):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("Old.md", (2019, 5, 6, 12, 0, 0)), "Long ago")
    buf.seek(0)
    bulk.import_zip(buf)
    old = library()["Old"]
    assert old["created_at"].startswith("2019-05-06") and old["updated_at"].startswith("2019-05-06")


def test_folders_of_the_same_name_stay_apart(client):
    bulk.import_zip(zipped({"V/Home/Notes/a.md": "a", "V/Work/Notes/b.md": "b", "V/Work/c.md": "c"}))
    assert {n["name"] for n in client.get("/api/notebooks").json()} >= {"Home / Notes", "Work / Notes", "Work"}


def test_two_notes_that_say_the_same_are_both_kept(library):
    bulk.import_zip(zipped({"Monday.md": "- [ ] stretch", "Tuesday.md": "- [ ] stretch"}))
    assert {"Monday", "Tuesday"} <= set(library())


# ---------- Notion ----------

ID = {n: f"{i:032x}" for i, n in enumerate(("work", "plan", "tasks", "paint", "tiles", "loose", "people"), 0xA1)}


def notion_export() -> io.BytesIO:
    top = "Private & Shared"
    work = f"{top}/Work"
    header = "Name,Status,Tags,Created,Owner,Empty\n"
    rows = (f'Paint,Done,"home, diy","December 1, 2025 9:30 AM",Sam (../People%20{ID["people"]}.md),\n'
            'Tiles,Open,,"December 2, 2025 9:30 AM",,\n')
    part = zipped({
        f"{top}/Work {ID['work']}.md": (
            f"# Work\n\n<aside>\n💡\n\nRead **this** first\n\n</aside>\n\n[Plan](Work/Plan%20{ID['plan']}.md)\n\n"
            f"[Tasks](Work/Tasks%20{ID['tasks']}.csv)\n\n"
            f"Also [here](https://www.notion.so/Loose-page-{ID['loose']}?pvs=21)\n\n- Toggle\n    \n    Hidden words\n"),
        f"{work}/Plan {ID['plan']}.md": "# Plan for the year, with a long title\n\n![photo.png](Plan/photo.png)\n",
        f"{work}/Plan/photo.png": PNG,
        f"{work}/People {ID['people']}.md": "# People\n\nSam and Priya",
        f"{work}/Tasks {ID['tasks']}.csv": "\ufeffName,Status\nPaint,Done\n",
        f"{work}/Tasks {ID['tasks']}_all.csv": "\ufeff" + header + rows,
        f"{work}/Tasks/Paint {ID['paint']}.md": (
            f"# Paint\n\nStatus: Done\nTags: home, diy\nCreated: December 1, 2025 9:30 AM\nOwner: Sam (../People%20{ID['people']}.md)\n\n"
            "Two coats. Status: not a value\n"),
        f"{work}/Tasks/Tiles {ID['tiles']}.md": "# Tiles\n\nStatus: Open\nCreated: December 2, 2025 9:30 AM\n",
        f"{top}/Loose page {ID['loose']}.md": "# Loose page\n\nOn its own",
    })
    return zipped({f"ExportBlock-{ID['work']}-Part-1.zip": part})


def test_a_notion_workspace_becomes_linked_notes_with_its_databases_as_tables(library, client):
    r = bulk.import_zip(notion_export())
    notes = library()
    assert set(notes) == {"Work", "Plan for the year, with a long title", "People", "Tasks", "Paint", "Loose page"}
    assert r == {"created": 6, "skipped": 0}
    work, tasks, paint = notes["Work"], notes["Tasks"], notes["Paint"]
    plan = notes["Plan for the year, with a long title"]
    body = work["body_html"]
    assert link(plan, "Plan") in body and link(tasks, "Tasks") in body and link(notes["Loose page"], "here") in body
    assert "<blockquote>" in body and "<strong>this</strong>" in body and "💡 Read" in body and "aside" not in body and "Hidden words" in body
    assert [f["filename"] for f in plan["files"]] == ["photo.png"]

    # Everything in the database, its columns that hold nothing left out. A row with a page of its own links to it.
    table = tasks["body_html"]
    assert table.count("<tr>") == 3 and "Empty" not in table and "Tiles" in table
    assert link(paint, "Paint") in table and link(notes["People"], "Sam") in table and ".md" not in table
    assert "<strong>Status:</strong> Done" in paint["body_html"] and "Two coats. Status: not a value" in paint["body_html"]
    assert sorted(paint["tags"]) == ["diy", "home"] and paint["created_at"] == "2025-12-01T09:30:00+00:00"

    where = {t: n["notebook_name"] for t, n in notes.items()}
    assert where == {"Work": "Work", plan["title"]: "Work", "People": "Work", "Tasks": "Tasks", "Paint": "Tasks", "Loose page": "Notion"}


def test_a_long_notion_database_keeps_all_its_rows_in_a_file(library, client):
    rows = "".join(f"Row {i},{i}\n" for i in range(1000))
    bulk.import_zip(zipped({f"Big {ID['tasks']}.csv": "Name,Number\n" + rows}))
    big = library()["Big"]
    assert big["body_html"].count("<tr>") == 301 and "of 1000 rows" in big["body_html"]
    (whole,) = big["files"]
    assert whole["filename"] == "Big.csv" and b"Row 999" in client.get(f"/api/files/{whole['id']}/content").content


def test_notions_html_export_is_refused_with_what_to_do(client):
    with pytest.raises(Refused, match="Markdown & CSV"):
        bulk.import_zip(zipped({"index.html": "<html>", f"Work {ID['work']}.html": "<html>"}))


# ---------- Bear, Joplin, Simplenote, Keep, Apple Notes ----------


def test_a_bear_backup_keeps_tags_dates_and_pictures_and_leaves_the_bin(library):
    def info(**ours):
        return json.dumps({"creatorIdentifier": "net.shinyfrog.bear", "net.shinyfrog.bear": ours})

    bulk.import_zip(zipped({
        "Notes/Sourdough.textbundle/text.markdown": "# Sourdough\n#recipes/bread #slow food# \n![](assets/my%20loaf.png)\n",
        "Notes/Sourdough.textbundle/assets/my loaf.png": PNG,
        "Notes/Sourdough.textbundle/info.json": info(creationDate="2024-02-03T10:00:00Z", modificationDate="2024-02-04T10:00:00Z"),
        "Notes/Old.textbundle/text.markdown": "# Old",
        "Notes/Old.textbundle/info.json": info(trashed=1),
    }))
    notes = library()
    assert set(notes) == {"Sourdough"}
    loaf = notes["Sourdough"]
    assert sorted(loaf["tags"]) == ["recipes/bread", "slow food"] and loaf["notebook_name"] == "Bear"
    assert loaf["created_at"].startswith("2024-02-03") and [f["filename"] for f in loaf["files"]] == ["my loaf.png"]


def test_a_joplin_export_keeps_notebooks_tags_files_and_links(library):
    ids = {n: hashlib.md5(n.encode()).hexdigest() for n in ("book", "a", "b", "bin", "tag", "nt", "file")}

    def item(title, body="", **fields):
        lines = "\n".join(f"{k}: {v}" for k, v in fields.items())
        return "\n\n".join(p for p in (title, body, lines) if p)

    when = {"created_time": "2023-01-02T03:04:05.678Z", "updated_time": "2023-02-02T03:04:05.678Z"}
    files = {
        f"{ids['book']}.md": item("Travel", id=ids["book"], parent_id="", type_=2),
        f"{ids['a']}.md": item("Lisbon", f"# Day one\n\nSee [Porto](:/{ids['b']}) and ![map](:/{ids['file']})\n\nnote: bring shoes",
                               id=ids["a"], parent_id=ids["book"], source_url="https://example.com/x", markup_language=1, type_=1, **when),
        f"{ids['b']}.md": item("Porto", "Bridges", id=ids["b"], parent_id=ids["book"], type_=1, **when),
        f"{ids['bin']}.md": item("Binned", "x", id=ids["bin"], parent_id=ids["book"], deleted_time=1700000000000, type_=1),
        f"{ids['tag']}.md": item("city", id=ids["tag"], type_=5),
        f"{ids['nt']}.md": item("", id=ids["nt"], note_id=ids["a"], tag_id=ids["tag"], type_=6),
        f"{ids['file']}.md": item("tram map.png", id=ids["file"], mime="image/png", file_extension="png", type_=4),
        f"resources/{ids['file']}.png": PNG,
    }
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for name, data in files.items():
            data = data if isinstance(data, bytes) else data.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    buf.seek(0)
    assert bulk.import_jex(buf) == {"created": 2, "skipped": 0}
    notes = library()
    assert set(notes) == {"Lisbon", "Porto"}
    lisbon = notes["Lisbon"]
    assert lisbon["notebook_name"] == "Travel" and lisbon["tags"] == ["city"] and lisbon["created_at"] == "2023-01-02T03:04:05+00:00"
    assert "<h1>Day one</h1>" in lisbon["body_html"] and "note: bring shoes" in lisbon["body_html"]
    assert link(notes["Porto"], "Porto") in lisbon["body_html"] and 'href="https://example.com/x"' in lisbon["body_html"]
    assert [f["filename"] for f in lisbon["files"]] == ["tram map.png"] and "type_" not in lisbon["body_html"]


def test_simplenote_notes_come_with_their_tags_and_dates_once_each(library):
    def note(i, content, **more):
        return {"id": f"n{i}", "content": content, "creationDate": "2022-01-02T03:04:05.000Z", "lastModified": "2022-03-02T03:04:05.000Z", **more}

    bulk.import_zip(zipped({
        "Packing.txt": "Packing\r\n- [x] Passport",
        "source/notes.json": json.dumps({
            "activeNotes": [note(1, "Packing\r\n- [x] Passport\r\n- [ ] Hat\r\n\r\n    and <this>", tags=["trips"]),
                            note(2, "# Ideas\n**bold** plan", markdown=True)],
            "trashedNotes": [note(3, "Gone")]}),
        "trash-Gone.txt": "Gone",
    }))
    notes = library()
    assert set(notes) == {"Packing", "Ideas"}
    packing = notes["Packing"]
    assert packing["tags"] == ["trips"] and packing["notebook_name"] == "Simplenote" and packing["updated_at"].startswith("2022-03-02")
    assert packing["body_html"].count('data-type="taskItem"') == 2 and "and &lt;this&gt;" in packing["body_html"]
    assert "<strong>bold</strong>" in notes["Ideas"]["body_html"]


def test_a_keep_picture_named_jpeg_in_the_note_and_jpg_beside_it_is_found(library):
    bulk.import_zip(zipped({
        "Takeout/archive_browser.html": "<html>",
        "Takeout/Keep/Shed.json": json.dumps({"title": "Shed", "userEditedTimestampUsec": 1765000000000000,
                                              "attachments": [{"filePath": "a1.jpeg", "mimetype": "image/jpeg"}]}),
        "Takeout/Keep/Shed.html": "copy", "Takeout/Keep/a1.jpg": b"\xff\xd8\xff"}))
    assert set(library()) == {"Shed"} and [f["filename"] for f in library()["Shed"]["files"]] == ["a1.jpg"]


def test_apple_notes_saved_as_markdown(library):
    bulk.import_zip(zipped({
        "Garden/Compost.md": "# Compost\nTurn it weekly\n- [ ] buy a fork\n\n![](Attachments/heap one.png)\n",
        "Garden/Attachments/heap one.png": PNG}))
    note = library()["Compost"]
    assert note["notebook_name"] == "Garden" and len(note["files"]) == 1 and 'data-type="taskItem"' in note["body_html"]


# ---------- Evernote ----------


def test_evernote_tasks_become_a_checklist_where_they_were(library):
    from app.importers.enex import import_enex

    def task(title, status, weight, **more):
        extra = "".join(f"<{k}>{v}</{k}>" for k, v in more.items())
        return (f"<task><title>{title}</title><taskStatus>{status}</taskStatus><sortWeight>{weight}</sortWeight>"
                f"<taskGroupNoteLevelID>G-1</taskGroupNoteLevelID>{extra}</task>")

    enex = ('<en-export><note><title>Move</title><content><![CDATA[<en-note><div>Before</div>'
            '<div style="--en-task-group:true; --en-id:g-1;"/><div>After</div></en-note>]]></content>'
            + task("Pack &amp; label", "open", "B", dueDate="20260105T090000Z") + task("Book van", "completed", "A") + "</note></en-export>")
    import_enex(io.BytesIO(enex.encode()), "Home")
    body = library()["Move"]["body_html"]
    assert body.count('data-type="taskItem"') == 2
    assert body.index("Before") < body.index("Book van") < body.index("Pack &amp; label (due 2026-01-05)") < body.index("After")


# ---------- how an import went, and undoing it ----------


def imported(client, name: str, data: io.BytesIO, app: str = "") -> dict:
    from app.jobs.syncs import import_uploaded_file

    r = client.post("/api/import", files={"file": (name, data.getvalue(), "application/zip")}, data={"app": app})
    assert r.status_code == 202, r.text
    from app.db import connect

    with connect() as c:
        payload = json.loads(c.execute("SELECT payload FROM jobs WHERE type = 'import_file' ORDER BY id DESC").fetchone()[0])
        c.execute("DELETE FROM jobs WHERE type = 'import_file'")
    import_uploaded_file(None, payload)
    return client.get("/api/imports").json()[0]


def test_an_import_says_what_came_in_and_what_was_left_out(client, monkeypatch):
    monkeypatch.setattr("app.worker.worker.wake", lambda: None)
    done = imported(client, "Vault.zip", zipped({"Vault/a.md": "a", "Vault/b.canvas": "{}"}), "Obsidian")
    assert (done["name"], done["state"], done["created"], done["total"]) == ("Obsidian: Vault.zip", "done", 1, 1)
    assert done["left_out"] == {"Obsidian canvas": 1} and done["notebooks"] == ["Vault"]
    refused = imported(client, "n.zip", zipped({f"Work {ID['work']}.html": "<html>"}), "Notion")
    assert refused["state"] == "failed" and "Markdown & CSV" in refused["error"]


def test_undoing_an_import_leaves_everything_else_and_lets_it_be_done_again(client, library, monkeypatch):
    monkeypatch.setattr("app.worker.worker.wake", lambda: None)
    mine = client.post("/api/items", json={"title": "Mine", "body_html": "<p>x</p>"}).json()
    files = {"Vault/a.md": "a", "Vault/b.md": "b", "Other/c.md": "c"}
    run = imported(client, "Vault.zip", zipped(files))
    changed = library()["b"]
    client.patch(f"/api/items/{changed['id']}", json={"body_html": "<p>b, and more since</p>"})

    assert client.post(f"/api/imports/{run['id']}/undo").json() == {"trashed": 2, "kept": 1}
    assert set(library()) == {"Mine", "b"} and library()["Mine"]["id"] == mine["id"]
    assert set(library(trashed=True)) == {"a", "c"}
    # The notebook left empty goes; the one still holding the changed note stays.
    assert {"Vault"} == {n["name"] for n in client.get("/api/notebooks").json()} & {"Vault", "Other"}
    assert client.get("/api/imports").json()[0]["state"] == "undone"

    again = imported(client, "Vault.zip", zipped(files))
    assert again["created"] == 2 and set(library()) == {"Mine", "a", "b", "c"}


def test_an_import_cut_off_and_started_again_finishes_without_doubles(client, library, monkeypatch):
    from app import items

    real, calls = items.create_item, []

    def cut_off(*a, **k):
        calls.append(1)
        if len(calls) == 2:
            raise ConnectionError("gone")
        return real(*a, **k)

    run = runs.start("Vault.zip")
    files = {"a.md": "see [[b]]", "b.md": "see [[a]]"}
    monkeypatch.setattr(items, "create_item", cut_off)
    with pytest.raises(ConnectionError):
        bulk.import_zip(zipped(files), run=run)
    monkeypatch.setattr(items, "create_item", real)
    assert bulk.import_zip(zipped(files), run=runs.Run(run.id)) == {"created": 2, "skipped": 0}
    notes = library()
    assert link(notes["b"], "b") in notes["a"]["body_html"] and link(notes["a"], "a") in notes["b"]["body_html"]


def test_made_up_text_is_read_quickly():
    """A pattern that takes long on awkward text would hold up the whole server."""
    import time

    from app.importers.notes import markdown_note

    for piece in ("](a a ", "==a ", "> [!", "[[a|", "<aside>", "#a ", " ^a", "![a|1", "%%", "- [ ] \n  "):
        start = time.monotonic()
        markdown_note("x", piece * (200_000 // len(piece)))
        assert time.monotonic() - start < 8, piece


def test_a_zip_inside_a_zip_made_to_fill_the_disk_is_left_out(monkeypatch):
    from app.importers import archive

    monkeypatch.setattr(archive, "MOST_UNPACKED", 1000)
    bomb = zipped({"Page.md": "Hello"}).getvalue() + b"\0" * 1_000_000
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("ExportBlock-1-Part-1.zip", bomb)
        z.writestr("ExportBlock-1-Part-2.zip", zipped({"Kept.md": "Hello"}).getvalue())
    with archive.open_zip(io.BytesIO(out.getvalue())) as found:
        assert list(found.entries) == ["Kept.md"] and found.left_out["damaged"] == 1
