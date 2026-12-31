"""Drive index, Drive backup/restore and trash, against an in-memory fake of the Drive API."""

import gzip
import json
import os
import re
import sqlite3
import sys
from datetime import UTC, datetime, timedelta

import pytest

FOLDER = "application/vnd.google-apps.folder"
DOC = "application/vnd.google-apps.document"
SHORTCUT = "application/vnd.google-apps.shortcut"
PDF = "application/pdf"
TEXT = "text/plain"
AUDIO = "audio/mpeg"
ROOT = "root-id"


class FakeDrive:
    """Just enough of Drive v3 for Harbour: files, the changes feed, resumable uploads and listing queries."""

    def __init__(self):
        self.files: dict[str, dict] = {}
        self.data: dict[str, bytes] = {}
        self.exports: dict[tuple[str, str], bytes] = {}
        self.changes: list[tuple[str, bool]] = []
        self.change_page_size = 1000
        self.seq = 0
        self.full_listings = 0
        self.downloads: list[str] = []
        self.folders_created = 0
        self.permissions: dict[str, list[dict]] = {}
        self.drives: list[dict] = []
        self.add(ROOT, "My Drive", FOLDER, parent=None, hidden=True)

    # ----- test-side helpers -----

    def add(self, file_id, name, mime=TEXT, parent=ROOT, data=b"", owned=True, props=None, hidden=False, modified=None):
        self.seq += 1
        stamp = (datetime(2024, 1, 1, tzinfo=UTC) + timedelta(seconds=self.seq)).isoformat(timespec="seconds")
        self.files[file_id] = {
            "id": file_id, "name": name, "mimeType": mime, "parents": [parent] if parent else [],
            "size": str(len(data)) if mime != FOLDER else None, "createdTime": stamp, "modifiedTime": modified or stamp,
            "webViewLink": f"https://drive.example/{file_id}", "trashed": False, "ownedByMe": owned,
            "appProperties": props or {}, "owners": [{"displayName": "Me" if owned else "Robin", "me": owned}],
            "capabilities": dict.fromkeys(("canEdit", "canRename", "canTrash", "canShare", "canCopy", "canAddChildren",
                                           "canMoveItemWithinDrive"), owned),
        }
        self.data[file_id] = data
        if not hidden:
            self.changes.append((file_id, False))
        return file_id

    def modify(self, file_id, *, name=None, data=None, parent=None):
        f = self.files[file_id]
        self.seq += 1
        f["modifiedTime"] = (datetime(2024, 6, 1, tzinfo=UTC) + timedelta(seconds=self.seq)).isoformat(timespec="seconds")
        if name is not None:
            f["name"] = name
        if parent is not None:
            f["parents"] = [parent]
        if data is not None:
            self.data[file_id] = data
            f["size"] = str(len(data))
        self.changes.append((file_id, False))

    def trash(self, file_id):
        self.files[file_id]["trashed"] = True
        self.changes.append((file_id, False))

    def remove(self, file_id, record=True):
        self.files.pop(file_id, None)
        self.data.pop(file_id, None)
        if record:
            self.changes.append((file_id, True))

    def children(self, parent):
        return [f for f in self.files.values() if parent in f["parents"] and not f["trashed"]]

    def names_in(self, folder_id):
        return sorted(f["name"] for f in self.children(folder_id))

    def find(self, name, parent=None):
        return next(f for f in self.files.values() if f["name"] == name and (parent is None or parent in f["parents"]))

    # ----- stand-ins for app.importers.gdrive -----

    def get_json(self, path, **params):
        from app.importers import gdrive

        if path == "/changes/startPageToken":
            return {"startPageToken": str(len(self.changes))}
        if path == "/files/root":
            return {"id": ROOT}
        if path == "/changes":
            start = int(params["pageToken"])
            batch = self.changes[start:start + self.change_page_size]
            out = [
                {"fileId": fid, "removed": True} if removed or fid not in self.files
                else {"fileId": fid, "removed": False, "file": dict(self.files[fid])}
                for fid, removed in batch
            ]
            end = start + len(batch)
            if end < len(self.changes):
                return {"changes": out, "nextPageToken": str(end)}
            return {"changes": out, "newStartPageToken": str(len(self.changes))}
        if path == "/files":
            return {"files": self._list(params)}
        if path == "/drives":
            return {"drives": self.drives}
        if m := re.fullmatch(r"/files/(.+)/permissions", path):
            return {"permissions": [dict(p) for p in self.permissions.get(m.group(1), [])]}
        if m := re.fullmatch(r"/files/(.+)", path):
            f = self.files.get(m.group(1))
            if not f:
                raise gdrive.DriveError("Drive API 404: File not found")
            return dict(f)
        raise AssertionError(f"unexpected Drive call {path} {params}")

    def _list(self, params):
        q = params["q"]
        if q.startswith("trashed = false and 'me' in owners"):
            self.full_listings += 1
            found = [dict(f) for f in self.files.values() if f["ownedByMe"] and not f["trashed"] and not f.get("hidden")
                     and f["id"] != ROOT]
            if params.get("orderBy") == "modifiedTime desc":
                found.sort(key=lambda f: f["modifiedTime"], reverse=True)
            return found
        if m := re.match(r"name = '(.+?)' and mimeType = '.+?' and trashed = false and appProperties has .*?"
                         r"(?: and '(.+?)' in parents)?$", q):
            name, parent = m.groups()
            return [{"id": f["id"]} for f in self.files.values()
                    if f["name"] == name and f["mimeType"] == FOLDER and not f["trashed"]
                    and f["appProperties"].get("recall") == "backup" and (not parent or parent in f["parents"])][:1]
        if q.startswith("sharedWithMe = true"):
            return [dict(f) for f in self.files.values() if not f["ownedByMe"] and not f["parents"] and not f["trashed"]]
        if m := re.match(r"fullText contains '(.+)' and not 'me' in owners", q):
            return [dict(f) for f in self.files.values() if not f["ownedByMe"] and m.group(1) in f["name"]]
        if m := re.fullmatch(r"'(.+?)' in parents and trashed = false", q):
            if params.get("corpora") == "allDrives":
                return [dict(f) for f in self.children(m.group(1))]
            kids = sorted(self.children(m.group(1)), key=lambda f: f["createdTime"], reverse=True)
            return [{k: f[k] for k in ("id", "name", "appProperties")} for f in kids][: params.get("pageSize", 100)]
        raise AssertionError(f"unexpected query {q}")

    def send_json(self, method, path, body=None, **params):
        from app.importers import gdrive

        body = body or {}
        if (method, path) == ("POST", "/files"):
            return dict(self.files[self.add(f"new-{self.seq + 1}", body["name"], body["mimeType"], parent=body["parents"][0])])
        m = re.fullmatch(r"/files/([^/]+)(/copy|/permissions)?(?:/(.+))?", path)
        file_id, what, permission = m.groups()
        f = self.files.get(file_id)
        if not f:
            raise gdrive.DriveError("Drive API 404: File not found")
        if what == "/copy":
            made = self.add(f"copy-{self.seq + 1}", body["name"], body.get("mimeType", f["mimeType"]),
                            parent=body.get("parents", f["parents"])[0], data=self.data[file_id], props=body.get("appProperties"))
            self.exports[(made, PDF)] = self.exports.get((file_id, PDF), b"")
            return dict(self.files[made])
        if what:
            have = self.permissions.setdefault(file_id, [])
            if method == "POST":
                have.append({"id": f"p{len(have) + 1}", **body})
            else:
                one = next(p for p in have if p["id"] == permission)
                one.update(body) if method == "PATCH" else have.remove(one)
            return {}
        assert method == "PATCH"
        f.update(body)
        if "addParents" in params:
            f["parents"] = [params["addParents"]]
        self.changes.append((file_id, False))
        return dict(f)

    def download(self, file_id, max_bytes):
        from app.importers import gdrive

        if file_id not in self.files:
            raise gdrive.DriveError("Drive API 404: File not found")
        self.downloads.append(file_id)
        return self.data[file_id]

    def export(self, file_id, mime):
        from app.importers import gdrive

        if (file_id, mime) not in self.exports:
            raise gdrive.DriveError(f"Drive API 400: cannot export to {mime}")
        return self.exports[(file_id, mime)]

    def create_folder(self, name, parent, props):
        self.folders_created += 1
        return self.add(f"folder-{self.seq + 1}", name, FOLDER, parent=parent, props=props)

    def upload(self, name, data, mime, parent, props):
        data = data.read_bytes() if hasattr(data, "read_bytes") else data
        return self.add(f"up-{self.seq + 1}", name, mime, parent=parent, data=data, props=props)

    def delete(self, file_id):
        if file_id in self.files:
            self.remove(file_id)


# ---------- fixtures ----------


def use_data_dir(monkeypatch, path):
    """Point Harbour at an empty install in `path`."""
    from app.config import get_settings
    from app.db import init_db
    for key, value in {
        "HARBOUR_DATA_DIR": str(path), "HARBOUR_AI": "off", "HARBOUR_APP_TOKEN": "", "HARBOUR_STORAGE_BACKEND": "local",
        "HARBOUR_TRANSCRIPTION": "local", "HARBOUR_LAYOUT": "off", "HARBOUR_AUTO_TITLES": "off",
        # Else it depends on which file ran before, and the real model reads every email: 20 seconds for a long one on GitHub.
        "HARBOUR_SEMANTIC": "off",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("HARBOUR_LOCAL_STORAGE_PATH", raising=False)
    get_settings.cache_clear()
    init_db()


@pytest.fixture
def install(tmp_path, monkeypatch):
    use_data_dir(monkeypatch, tmp_path / "install-a")
    yield lambda name: use_data_dir(monkeypatch, tmp_path / name)
    from app.config import get_settings

    get_settings.cache_clear()


@pytest.fixture
def drive(install, monkeypatch):
    from app import drive_index
    from app.importers import gdrive

    fake = FakeDrive()
    for name in ("get_json", "send_json", "download", "export", "create_folder", "upload"):
        monkeypatch.setattr(gdrive, name, getattr(fake, name))
    call = gdrive.call
    monkeypatch.setattr(gdrive, "call", lambda method, url, **kw: fake.delete(url.rsplit("/", 1)[-1]) if method == "DELETE"
                        else call(method, url, **kw))
    # Through whatever download is at the time, so tests that replace it still apply.
    monkeypatch.setattr(gdrive, "download_to", lambda file_id, dest, max_bytes: dest.write_bytes(gdrive.download(file_id, max_bytes)))
    monkeypatch.setattr(gdrive, "media_source", lambda file_id: (f"https://media.example/{file_id}", {}))
    monkeypatch.setattr(drive_index, "transcribe_source", lambda url, headers: f"spoken words from {url.rsplit('/', 1)[-1]}")
    return fake


@pytest.fixture
def client(install):
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


def connect_google(scopes=None, token="refresh-1"):
    from app.db import kv_set
    from app.importers import gdrive

    kv_set("gdrive_credentials", json.dumps({"scopes": gdrive.SCOPES if scopes is None else scopes, "refresh_token": token}))


def drain():
    from app import worker

    while worker.run_once():
        pass


def sql(query, *args):
    from app.db import connect

    with connect() as c:
        return [dict(r) for r in c.execute(query, args)]


def search(client, q):
    return [i["title"] for i in client.get("/api/items", params={"q": q}).json()["items"]]


def browse(folder=None):
    from app import drive_index

    return drive_index.browse(folder)


def titles(page):
    return sorted(i["title"] for i in page["items"])


def folder_names(page):
    return sorted(f["name"] for f in page["folders"])


# ---------- Drive index: syncing ----------


def test_full_sync_indexes_folders_and_files_and_makes_them_searchable(drive, client):
    from app import drive_index

    drive.add("f-docs", "Documents", FOLDER)
    drive.add("a", "tax_return-2023.pdf", PDF, parent="f-docs")
    drive.add("b", "holiday photo", "image/jpeg")

    drive_index.sync()

    root = browse()
    assert folder_names(root) == ["Documents"]
    assert titles(root) == ["holiday photo"]
    assert titles(browse("f-docs")) == ["tax return 2023"]
    assert search(client, "holiday") == ["holiday photo"]


def test_a_first_sync_reads_the_newest_files_first(drive):
    from app import drive_index
    from app.db import connect

    drive.add("old", "old notes", modified="2019-03-01T00:00:00+00:00")
    drive.add("new", "new notes", modified="2026-11-01T00:00:00+00:00")
    drive.add("mid", "mid notes", modified="2023-05-01T00:00:00+00:00")

    drive_index.sync()

    with connect() as c:
        order = [r["title"] for r in c.execute(
            "SELECT i.title FROM jobs j JOIN items i ON i.id = j.item_id WHERE j.type = 'drive_text' ORDER BY j.id")]
    assert order == ["new notes", "mid notes", "old notes"]


def test_full_sync_ignores_trashed_foreign_shortcut_and_backup_files(drive):
    from app import drive_index

    drive.add("keep", "keep me")
    drive.add("gone", "in the bin")
    drive.trash("gone")
    drive.add("theirs", "shared with me", owned=False)
    drive.add("link", "a shortcut", SHORTCUT)
    drive.add("copy", "backup copy", props={"recall": "backup"})

    drive_index.sync()

    assert titles(browse()) == ["keep me"]


def test_sync_applies_only_changes_after_the_first_scan(drive):
    from app import drive_index

    drive.add("a", "alpha")
    drive_index.sync()
    drive.add("b", "beta")
    drive.modify("a", name="alpha renamed")

    drive_index.sync()

    assert drive.full_listings == 1
    assert titles(browse()) == ["alpha renamed", "beta"]


def test_a_change_token_drive_has_forgotten_starts_a_full_scan(drive, monkeypatch):
    from app import drive_index
    from app.db import kv_set
    from app.importers import gdrive

    drive.add("a", "alpha")
    drive_index.sync()
    drive.add("b", "beta")
    kv_set("drive_page_token", "expired")
    real = gdrive.get_json

    def forgets(path, **params):
        if path == "/changes" and params.get("pageToken") == "expired":
            raise gdrive.DriveError("Drive API 400: Invalid Value")
        return real(path, **params)

    monkeypatch.setattr(gdrive, "get_json", forgets)
    drive_index.sync()
    assert drive.full_listings == 2 and titles(browse()) == ["alpha", "beta"]


def test_sync_with_no_changes_leaves_index_alone(drive):
    from app import drive_index

    drive.add("a", "alpha")
    drive_index.sync()
    before = sql("SELECT id, item_id FROM drive_files")

    drive_index.sync()

    assert sql("SELECT id, item_id FROM drive_files") == before


def test_changes_feed_spanning_several_pages_is_fully_applied(drive):
    from app import drive_index

    drive_index.sync()
    drive.change_page_size = 2
    for n in range(5):
        drive.add(f"f{n}", f"file {n}")

    drive_index.sync()

    assert len(browse()["items"]) == 5
    drive.add("late", "late file")
    drive_index.sync()
    assert len(browse()["items"]) == 6


@pytest.mark.parametrize("how", ["deleted", "trashed"])
def test_file_removed_in_drive_leaves_index_and_search(drive, client, how):
    from app import drive_index

    drive.add("a", "quarterly report")
    drive_index.sync()
    assert search(client, "quarterly") == ["quarterly report"]

    drive.remove("a") if how == "deleted" else drive.trash("a")
    drive_index.sync()

    assert search(client, "quarterly") == []
    assert browse()["items"] == []
    assert sql("SELECT id FROM items WHERE source = 'drive'") == []


def test_removing_a_folder_removes_everything_inside_it(drive, client):
    from app import drive_index

    drive.add("f1", "Projects", FOLDER)
    drive.add("f2", "Old", FOLDER, parent="f1")
    drive.add("a", "deep file", parent="f2")
    drive_index.sync()
    assert search(client, "deep") == ["deep file"]

    drive.remove("f1")
    drive_index.sync()

    assert search(client, "deep") == []
    assert sql("SELECT id FROM drive_files") == []


def test_moving_a_file_updates_browse(drive):
    from app import drive_index

    drive.add("f1", "Work", FOLDER)
    drive.add("a", "memo")
    drive_index.sync()

    drive.modify("a", parent="f1")
    drive_index.sync()

    assert titles(browse()) == []
    assert titles(browse("f1")) == ["memo"]


def test_forced_full_sync_drops_files_that_vanished_without_a_change_event(drive):
    from app import drive_index

    drive.add("a", "alpha")
    drive.add("b", "beta")
    drive_index.sync()
    drive.remove("b", record=False)

    drive_index.sync()
    assert titles(browse()) == ["alpha", "beta"]

    drive_index.sync(full=True)
    assert titles(browse()) == ["alpha"]


def test_renaming_in_drive_updates_an_automatic_title_but_not_a_chosen_one(drive, client):
    from app import drive_index

    drive.add("a", "draft one.txt")
    drive.add("b", "draft two.txt")
    drive_index.sync()
    chosen = sql("SELECT item_id FROM drive_files WHERE id = 'b'")[0]["item_id"]
    client.patch(f"/api/items/{chosen}", json={"title": "My own title"})

    drive.modify("a", name="final one.txt")
    drive.modify("b", name="final two.txt")
    drive_index.sync()

    assert titles(browse()) == ["My own title", "final one"]


def test_file_already_imported_in_full_is_not_indexed_twice(drive, client):
    from app import drive_index
    from app.items import ingest_file

    ingest_file("report.txt", b"hello", TEXT, source="gdrive", source_ref="a")
    drive.add("a", "report.txt")

    drive_index.sync()

    assert sql("SELECT text_state, item_id FROM drive_files WHERE id = 'a'") == [{"text_state": "imported", "item_id": None}]
    assert sql("SELECT id FROM items WHERE source = 'drive'") == []


# ---------- Drive index: text ----------


def test_text_is_fetched_by_the_worker_and_becomes_searchable(drive, client):
    from app import drive_index

    drive.add("a", "minutes.txt", TEXT, data=b"We agreed to repaint the zebra crossing.")
    drive.add("b", "Plan", DOC)
    drive.exports[("b", TEXT)] = b"Launch the kayak rental in spring."
    drive.exports[("b", "text/markdown")] = b"# Launch\n\nkayak rental"
    drive_index.sync()
    assert search(client, "zebra") == [] and search(client, "kayak") == []

    drain()

    assert search(client, "zebra") == ["minutes"]
    assert search(client, "kayak") == ["Plan"]
    item_id = sql("SELECT item_id FROM drive_files WHERE id = 'b'")[0]["item_id"]
    assert client.get(f"/api/items/{item_id}").json()["extracted_markdown"].startswith("# Launch")
    assert drive_index.status()["text_done"] == 2


def test_text_is_not_fetched_again_until_the_file_changes(drive, client):
    from app import drive_index

    drive.add("a", "notes.txt", TEXT, data=b"first version about pelicans")
    drive_index.sync()
    drain()
    assert drive.downloads == ["a"]

    drive_index.sync(full=True)
    drain()
    assert drive.downloads == ["a"]

    drive.modify("a", data=b"second version about walruses")
    drive_index.sync()
    drain()
    assert drive.downloads == ["a", "a"]
    assert search(client, "walruses") == ["notes"]
    assert search(client, "pelicans") == []


def test_forcing_extraction_refetches_unchanged_file(drive):
    from app import drive_index

    drive.add("a", "notes.txt", TEXT, data=b"content")
    drive_index.sync()
    drain()
    item_id = sql("SELECT item_id FROM drive_files WHERE id = 'a'")[0]["item_id"]

    drive_index.extract_text(item_id, force=True)

    assert drive.downloads == ["a", "a"]


def test_file_deleted_before_its_text_was_fetched_is_marked_failed_without_error(drive):
    from app import drive_index

    drive.add("a", "notes.txt", TEXT, data=b"content")
    drive_index.sync()
    drive.remove("a", record=False)
    item_id = sql("SELECT item_id FROM drive_files WHERE id = 'a'")[0]["item_id"]

    drive_index.extract_text(item_id)

    assert sql("SELECT text_state FROM drive_files WHERE id = 'a'") == [{"text_state": "failed"}]


def test_outages_are_raised_so_the_job_retries_and_the_file_waits(drive, monkeypatch):
    from app import drive_index
    from app.importers import gdrive

    drive.add("a", "notes.txt", TEXT, data=b"content")
    drive_index.sync()
    item_id = sql("SELECT item_id FROM drive_files WHERE id = 'a'")[0]["item_id"]

    def boom(file_id, max_bytes):
        raise gdrive.DriveError("Drive API 500: backend error")

    monkeypatch.setattr(gdrive, "download", boom)
    with pytest.raises(gdrive.DriveError):
        drive_index.extract_text(item_id)

    assert drive_index.status()["text_failed"] == 0


def test_a_file_that_cant_be_read_is_marked_failed_without_failing_the_job(drive, monkeypatch):
    from app import drive_index

    drive.add("a", "photo.jpg", "image/jpeg", data=b"not really a jpeg")
    drive_index.sync()
    item_id = sql("SELECT item_id FROM drive_files WHERE id = 'a'")[0]["item_id"]

    def unreadable(data, name, mime):
        raise ValueError("cannot identify image file")

    monkeypatch.setattr(drive_index, "extract", unreadable)
    drive_index.extract_text(item_id)

    assert sql("SELECT text_state FROM drive_files WHERE id = 'a'") == [{"text_state": "failed"}]


def test_audio_is_indexed_by_name_only_until_its_folder_opts_in(drive, client):
    from app import drive_index

    drive.add("a", "standup.mp3", AUDIO, data=b"\x00")
    drive_index.sync()
    drain()

    assert search(client, "standup") == ["standup"]
    assert sql("SELECT text_state FROM drive_files WHERE id = 'a'") == [{"text_state": "none"}]


# ---------- Drive index: transcription opt-in ----------


def test_opting_a_folder_in_transcribes_its_audio_including_subfolders(drive, client):
    from app import drive_index

    drive.add("rec", "Recordings", FOLDER)
    drive.add("sub", "2024", FOLDER, parent="rec")
    drive.add("a", "call.mp3", AUDIO, parent="rec", data=b"\x00")
    drive.add("b", "meeting.mp3", AUDIO, parent="sub", data=b"\x00")
    drive.add("c", "elsewhere.mp3", AUDIO, data=b"\x00")
    drive_index.sync()

    assert drive_index.set_transcribe("rec", True) == 2
    drain()

    assert sorted(search(client, "spoken")) == ["call", "meeting"]
    assert sql("SELECT text_state FROM drive_files WHERE id = 'c'") == [{"text_state": "none"}]
    assert browse("rec")["transcribe"]["setting"] == "on"
    assert browse("sub")["transcribe"]["setting"] == "inherited"
    assert browse()["transcribe"]["setting"] is None


def test_audio_added_later_to_an_opted_in_folder_is_transcribed(drive, client):
    from app import drive_index

    drive.add("rec", "Recordings", FOLDER)
    drive_index.sync()
    drive_index.set_transcribe("rec", True)

    drive.add("a", "new.mp3", AUDIO, parent="rec", data=b"\x00")
    drive_index.sync()
    drain()

    assert search(client, "spoken") == ["new"]


def test_opting_out_cancels_transcriptions_that_have_not_started(drive):
    from app import drive_index

    drive.add("rec", "Recordings", FOLDER)
    drive.add("a", "call.mp3", AUDIO, parent="rec", data=b"\x00")
    drive_index.sync()
    drive_index.set_transcribe("rec", True)
    assert drive_index.status()["media_pending"] == 1

    assert drive_index.set_transcribe("rec", False) == 1

    assert drive_index.status()["media_pending"] == 0
    assert sql("SELECT id FROM jobs WHERE type = 'drive_text' AND status = 'pending'") == []
    assert drive_index.status()["transcribe_folders"] == 0


def test_transcribe_endpoint_reports_files_affected(drive, client):
    from app import drive_index

    drive.add("rec", "Recordings", FOLDER)
    drive.add("a", "call.mp3", AUDIO, parent="rec", data=b"\x00")
    drive_index.sync()

    r = client.put("/api/drive/folders/rec/transcribe", json={"enabled": True})

    assert r.json() == {"affected": 1}
    assert client.get("/api/drive/browse", params={"folder": "rec"}).json()["transcribe"]["media"] == 1


# ---------- Drive index: browse, path, status, forget ----------


def test_browse_reports_path_counts_and_root_name(drive):
    from app import drive_index

    drive.add("f1", "Work", FOLDER)
    drive.add("f2", "2024", FOLDER, parent="f1")
    drive.add("a", "x.txt", parent="f2")
    drive.add("b", "y.txt", parent="f2")
    drive_index.sync()

    root = browse()
    assert root["folder"] == {"id": ROOT, "name": "My Drive"} and root["path"] == []
    assert root["folders"] == [{"id": "f1", "name": "Work", "count": 1}]

    deep = browse("f2")
    assert deep["folder"] == {"id": "f2", "name": "2024"}
    assert [p["name"] for p in deep["path"]] == ["Work", "2024"]
    assert browse("root")["folder"]["id"] == ROOT


def test_browse_lists_folders_alphabetically_ignoring_case(drive):
    from app import drive_index

    for fid, name in (("1", "zebra"), ("2", "Apple"), ("3", "mango")):
        drive.add(fid, name, FOLDER)
    drive_index.sync()

    assert [f["name"] for f in browse()["folders"]] == ["Apple", "mango", "zebra"]


def test_folder_path_stops_on_a_loop(drive):
    from app import drive_index
    from app.db import connect

    drive.add("f1", "A", FOLDER)
    drive.add("f2", "B", FOLDER, parent="f1")
    drive_index.sync()
    with connect() as c:
        c.execute("UPDATE drive_files SET parent_id = 'f2' WHERE id = 'f1'")
        path = drive_index.folder_path(c, "f2")

    assert sorted(p["id"] for p in path) == ["f1", "f2"]


def test_folder_path_of_unknown_folder_is_empty(drive):
    from app import drive_index
    from app.db import connect

    with connect() as c:
        assert drive_index.folder_path(c, "nope") == []
        assert drive_index.folder_path(c, None) == []


def test_status_counts_files_text_state_and_folders(drive):
    from app import drive_index

    assert drive_index.status()["indexed"] is False
    drive.add("f1", "Dir", FOLDER)
    drive.add("a", "a.txt", TEXT, data=b"x")
    drive.add("b", "b.mp3", AUDIO, data=b"x")
    drive_index.sync()

    s = drive_index.status()
    assert (s["files"], s["folders"], s["text_pending"], s["name_only"], s["indexed"]) == (2, 1, 1, 1, True)
    drain()
    assert drive_index.status()["text_done"] == 1
    assert drive_index.status()["last_sync"]


def test_forget_removes_drive_items_but_keeps_local_ones(drive, client):
    from app import drive_index
    from app.db import kv_get

    note = client.post("/api/items", json={"title": "Local note", "body_html": "<p>stays</p>"}).json()["id"]
    drive.add("a", "drive file.txt", TEXT, data=b"x")
    drive_index.sync()
    assert search(client, "drive") == ["drive file"]

    drive_index.forget()

    assert search(client, "drive") == []
    assert sql("SELECT id FROM drive_files") == []
    assert sql("SELECT id FROM jobs WHERE type = 'drive_text' AND status = 'pending'") == []
    assert client.get(f"/api/items/{note}").status_code == 200
    assert kv_get("drive_page_token") is None and not drive_index.status()["indexed"]


def test_syncing_again_after_forget_does_a_full_scan(drive):
    from app import drive_index

    drive.add("a", "alpha")
    drive_index.sync()
    drive_index.forget()

    drive_index.sync()

    assert drive.full_listings == 2
    assert titles(browse()) == ["alpha"]


def test_trashed_drive_item_is_hidden_from_search_and_browse_until_restored(drive, client):
    from app import drive_index

    drive.add("a", "lease agreement")
    drive_index.sync()
    item_id = sql("SELECT item_id FROM drive_files WHERE id = 'a'")[0]["item_id"]

    client.delete(f"/api/items/{item_id}")
    assert search(client, "lease") == [] and browse()["items"] == []
    drive.modify("a", name="lease agreement v2")
    drive_index.sync()
    assert search(client, "lease") == []

    client.post(f"/api/items/{item_id}/restore")
    assert search(client, "lease") == ["lease agreement v2"]
    assert titles(browse()) == ["lease agreement v2"]


# ---------- Drive backup ----------


def make_item_with_file(client, name="note.txt", content=b"backup me"):
    r = client.post("/api/upload", files={"files": (name, content, TEXT)})
    drain()
    return r.json()["ids"][0]


def backup_folders(drive):
    root = drive.find("Harbour backup")["id"]
    return drive.find("files", root)["id"], drive.find("database", root)["id"]


def test_backup_uploads_each_local_file_once(drive, client):
    from app import drive_backup

    connect_google()
    item = make_item_with_file(client, "note.txt", b"backup me")
    file_row = sql("SELECT id, storage_key FROM files WHERE item_id = ?", item)[0]

    drive_backup.run()
    files_folder, _ = backup_folders(drive)

    assert drive.names_in(files_folder) == [f"{file_row['id']}-note.txt"]
    copy = drive.find(f"{file_row['id']}-note.txt")
    assert drive.data[copy["id"]] == b"backup me"
    assert copy["appProperties"] == {"recall": "backup", "file_id": file_row["id"]}

    make_item_with_file(client, "second.txt", b"two")
    drive_backup.run()
    assert len(drive.names_in(files_folder)) == 2
    assert len([f for f in drive.files.values() if f["name"] == f"{file_row['id']}-note.txt"]) == 1


def test_backup_reuses_its_drive_folders(drive, client):
    from app import drive_backup

    connect_google()
    make_item_with_file(client)
    drive_backup.run()
    created = drive.folders_created

    drive_backup.run()

    assert created == 3 and drive.folders_created == 3


def test_backup_recreates_folders_if_the_user_trashed_them(drive, client):
    from app import drive_backup

    connect_google()
    drive_backup.run()
    drive.trash(drive.find("Harbour backup")["id"])

    drive_backup.run(force_snapshot=True)

    root = [f for f in drive.files.values() if f["name"] == "Harbour backup" and not f["trashed"]]
    assert len(root) == 1
    assert len(drive.names_in(drive.find("database", root[0]["id"])["id"])) == 1


def test_backup_uploads_everything_again_if_its_folder_was_trashed(drive, client):
    from app import drive_backup

    connect_google()
    make_item_with_file(client, "note.txt", b"backup me")
    drive_backup.run()
    drive.trash(drive.find("Harbour backup")["id"])

    drive_backup.run()

    root = next(f for f in drive.files.values() if f["name"] == "Harbour backup" and not f["trashed"])
    assert len(drive.names_in(drive.find("files", root["id"])["id"])) == 1


def test_backup_replaces_a_trashed_files_folder(drive, client):
    from app import drive_backup

    connect_google()
    make_item_with_file(client, "note.txt", b"backup me")
    drive_backup.run()
    old_files, _ = backup_folders(drive)
    drive.trash(old_files)

    make_item_with_file(client, "second.txt", b"two")
    drive_backup.run()

    new_files = next(f["id"] for f in drive.files.values() if f["name"] == "files" and not f["trashed"])
    assert new_files != old_files and len(drive.names_in(new_files)) == 2


def test_backup_snapshot_is_a_restorable_database_without_google_credentials(drive, client, tmp_path):
    from app import drive_backup

    connect_google(token="super-secret")
    client.post("/api/items", json={"title": "Snapshot me", "body_html": "<p>x</p>"})

    drive_backup.run()
    _, db_folder = backup_folders(drive)

    [name] = drive.names_in(db_folder)
    assert re.fullmatch(r"recall-\d{4}-\d\d-\d\d-\d{4}\.db\.gz", name)
    raw = gzip.decompress(drive.data[drive.find(name)["id"]])
    (tmp_path / "snapshot.db").write_bytes(raw)
    conn = sqlite3.connect(tmp_path / "snapshot.db")
    assert conn.execute("SELECT title FROM items").fetchall() == [("Snapshot me",)]
    assert conn.execute("SELECT COUNT(*) FROM kv WHERE key LIKE 'gdrive_%'").fetchone()[0] == 0


def test_backup_snapshot_file_does_not_contain_the_refresh_token_bytes(drive):
    from app import drive_backup

    connect_google(token="super-secret")
    drive_backup.run()
    _, db_folder = backup_folders(drive)

    [name] = drive.names_in(db_folder)
    assert b"super-secret" not in gzip.decompress(drive.data[drive.find(name)["id"]])


def test_backup_leaves_out_every_sign_in_and_key(drive, client, install):
    from app import drive_backup
    from app.db import kv_get, kv_set, transaction
    from app.modules.finance.backend import sync

    connect_google(token="old-install")
    kv_set("google_accounts", json.dumps([{"id": "g2", "email": "work@example.com"}]))
    for key in ("gdrive_credentials@g2", "ai_key:openai", "plants_plantnet_key", "finance_bank_states"):
        kv_set(key, '"hidden-secret"')
    with transaction() as c:
        c.execute("INSERT INTO fin_links (id, provider, aspsp, country, session_id, status, created_at) "
                  "VALUES ('l1', 'monzo', 'Monzo', 'GB', 'hidden-secret', 'active', '2026-01-01')")
    drive_backup.run()
    _, db_folder = backup_folders(drive)
    [name] = drive.names_in(db_folder)
    assert b"hidden-secret" not in gzip.decompress(drive.data[drive.find(name)["id"]])
    # The library itself keeps them.
    assert kv_get("ai_key:openai") and sql("SELECT session_id FROM fin_links")[0]["session_id"] == "hidden-secret"

    install("install-b")
    connect_google(token="new-install")
    kv_set("ai_key:gemini", "new-key")
    drive_backup.restore()
    assert kv_get("ai_key:gemini") == "new-key"
    assert kv_get("gdrive_error@g2") == "Reconnect work@example.com in Settings."
    [link] = sync.links()
    assert link["status"] == "expired" and "again" in link["last_error"]


def test_snapshot_is_taken_daily_unless_forced(drive):
    from app import drive_backup
    from app.db import kv_set

    connect_google()
    drive_backup.run()
    drive_backup.run()
    _, db_folder = backup_folders(drive)
    assert len(drive.names_in(db_folder)) == 1

    drive_backup.run(force_snapshot=True)
    assert len(drive.names_in(db_folder)) == 2

    kv_set("drive_backup_db_at", (datetime.now(UTC) - timedelta(hours=25)).isoformat())
    drive_backup.run()
    assert len(drive.names_in(db_folder)) == 3


def test_only_the_newest_14_snapshots_are_kept(drive):
    from app import drive_backup

    connect_google()
    for _ in range(17):
        drive_backup.run(force_snapshot=True)

    _, db_folder = backup_folders(drive)
    kept = sorted(f["createdTime"] for f in drive.children(db_folder))
    assert len(kept) == 14
    all_ever = sorted(f["createdTime"] for f in drive.files.values() if db_folder in f["parents"])
    assert kept == all_ever[-14:]


def test_clearing_old_snapshots_leaves_everything_else_in_the_folder(drive):
    from app import drive_backup

    connect_google()
    drive_backup.run(force_snapshot=True)
    _, db_folder = backup_folders(drive)
    drive.add("mine", "Holiday.jpg", parent=db_folder)
    drive.add("renamed", "recall-2020-01-01-0900.db.gz", parent=db_folder)
    other = {"recall": "backup", "library": "another-harbour"}
    drive.add("other", "recall-2024-01-01-0900.db.gz", parent=db_folder, props=other)
    for f in ("mine", "renamed", "other"):
        drive.files[f]["createdTime"] = "2020-01-01T00:00:00+00:00"
    for _ in range(15):
        drive_backup.run(force_snapshot=True)
    assert {"mine", "renamed", "other"} <= set(drive.files) and len(drive.children(db_folder)) == 17


def test_backups_leave_out_what_was_on_its_way_to_google(drive, client, install):
    from app import drive_backup, items
    from app.db import kv_get, kv_set, now, transaction

    connect_google()
    kv_set("mail_archiving", "[1]")
    with transaction() as c:
        for kind in ("drive_push", "mail_send", "mail_unsubscribe", "organise"):
            items.enqueue(c, kind, None, {})
        c.execute("INSERT INTO mail_drafts (id, subject, status, created_at, updated_at) VALUES ('d', 'Offer', 'waiting', ?, ?)",
                  (now(), now()))
    drive_backup.run()
    assert len(sql("SELECT 1 FROM jobs WHERE type = 'mail_send'")) == 1
    install("install-b")
    connect_google()
    drive_backup.restore()
    assert {j["type"] for j in sql("SELECT type FROM jobs WHERE status = 'pending'")} & {
        "drive_push", "mail_send", "mail_unsubscribe", "organise"} == {"organise"}
    # The email isn't lost: it waits to be looked at and sent by hand.
    [draft] = client.get("/api/mail/drafts").json()["drafts"]
    assert draft["status"] == "failed" and "Look in Sent" in draft["error"] and kv_get("mail_archiving") is None


def test_deleted_files_are_flagged_missing_and_their_copies_expire_after_30_days(drive, client):
    from app import drive_backup
    from app.db import connect

    connect_google()
    item = make_item_with_file(client, "old.txt", b"bye")
    file_id = sql("SELECT id FROM files WHERE item_id = ?", item)[0]["id"]
    drive_backup.run()
    copy_name = f"{file_id}-old.txt"

    client.delete(f"/api/items/{item}")
    client.delete(f"/api/items/{item}", params={"permanent": True})
    drive_backup.run()

    assert sql("SELECT missing_since FROM backups WHERE file_id = ?", file_id)[0]["missing_since"]
    assert drive.find(copy_name)["trashed"] is False

    with connect() as c:
        c.execute("UPDATE backups SET missing_since = ?", ((datetime.now(UTC) - timedelta(days=31)).isoformat(),))
    drive_backup.run()

    assert sql("SELECT * FROM backups") == []
    assert copy_name not in [f["name"] for f in drive.files.values()]


def test_run_needs_the_backup_permission(drive):
    from app import drive_backup
    from app.importers import gdrive

    connect_google(scopes=[gdrive.READ_SCOPE])

    with pytest.raises(gdrive.DriveError, match="reconnect"):
        drive_backup.run()
    assert drive.folders_created == 0


def test_backup_status_counts_progress_and_surfaces_job_errors(drive, client):
    from app import drive_backup
    from app.db import transaction
    from app.items import enqueue

    connect_google(scopes=[])
    s = drive_backup.status()
    assert (s["enabled"], s["allowed"], s["last_backup"], s["error"]) == (False, False, None, None)

    with transaction() as c:
        enqueue(c, "drive_backup")
    assert drive_backup.status()["running"] is True
    drain()
    assert "reconnect" in drive_backup.status()["error"]

    connect_google()
    make_item_with_file(client)
    make_item_with_file(client, "b.txt", b"b")
    assert drive_backup.status()["files_total"] == 2 and drive_backup.status()["files_backed_up"] == 0
    drive_backup.run()
    s = drive_backup.status()
    assert (s["files_total"], s["files_backed_up"], s["allowed"]) == (2, 2, True)
    assert s["last_backup"] and s["last_snapshot"]


def test_set_enabled_toggles(drive):
    from app import drive_backup

    assert not drive_backup.enabled()
    drive_backup.set_enabled(True)
    assert drive_backup.enabled()
    drive_backup.set_enabled(False)
    assert not drive_backup.enabled()


def test_enabling_backup_through_the_api_runs_it_in_the_background(drive, client):
    connect_google()
    make_item_with_file(client)

    r = client.put("/api/drive/backup", json={"enabled": True})
    assert r.status_code == 200 and r.json()["enabled"] is True
    drain()

    assert client.get("/api/drive/status").json()["backup"]["files_backed_up"] == 1


def test_backup_api_refuses_without_connection_or_permission(drive, client):
    from app.importers import gdrive

    assert client.put("/api/drive/backup", json={"enabled": True}).status_code == 400
    connect_google(scopes=[gdrive.READ_SCOPE])
    assert client.put("/api/drive/backup", json={"enabled": True}).status_code == 400
    assert client.post("/api/drive/backup/run").status_code == 400


def test_backup_now_forces_a_snapshot(drive, client):
    connect_google()
    client.post("/api/drive/backup/run")
    drain()
    client.post("/api/drive/backup/run")
    drain()

    _, db_folder = backup_folders(drive)
    assert len(drive.names_in(db_folder)) == 2


# ---------- restore ----------


def backed_up_install(drive, client):
    """An install with one note, one uploaded file and a fresh backup in Drive."""
    connect_google(token="old-install")
    client.post("/api/items", json={"title": "Remember the milk", "body_html": "<p>semi skimmed</p>", "tags": ["home"]})
    item = make_item_with_file(client, "receipt.txt", b"receipt for a kayak paddle")
    from app import drive_backup

    drive_backup.run()
    return item


def test_restore_rebuilds_a_fresh_install_from_the_backup(drive, client, install):
    from app import drive_backup
    from app.db import kv_get
    from app.importers import gdrive

    item = backed_up_install(drive, client)
    file = sql("SELECT id, storage_key FROM files WHERE item_id = ?", item)[0]

    install("install-b")
    connect_google(token="new-install")
    result = drive_backup.restore()

    assert result["snapshot"].endswith(".db.gz") and result["files_downloaded"] == 1
    assert sorted(search(client, "milk") + search(client, "kayak")) == ["Remember the milk", "receipt"]
    assert client.get("/api/items", params={"tag": "home"}).json()["items"][0]["title"] == "Remember the milk"
    assert client.get(f"/api/files/{file['id']}/content").content == b"receipt for a kayak paddle"
    assert json.loads(kv_get("gdrive_credentials"))["refresh_token"] == "new-install"
    assert gdrive.connected()


def test_restore_carries_on_past_a_file_it_cannot_download(drive, client, install, monkeypatch):
    from app import drive_backup
    from app.importers import gdrive

    backed_up_install(drive, client)
    install("install-b")
    connect_google(token="new-install")
    real = gdrive.download

    def missing_files(file_id, limit):
        if limit > 2 * 1024**3:
            raise gdrive.DriveError("Drive API 404: not found")
        return real(file_id, limit)

    monkeypatch.setattr(gdrive, "download", missing_files)
    result = drive_backup.restore()

    assert result["files_downloaded"] == 0 and result["files_failed"] == 1
    assert search(client, "milk") == ["Remember the milk"]


def test_restore_forgets_cached_backup_folder_ids(drive, client, install):
    from app import drive_backup
    from app.db import kv_get

    backed_up_install(drive, client)
    assert kv_get("drive_backup_folders")
    install("install-b")
    connect_google()

    drive_backup.restore()

    assert kv_get("drive_backup_folders") is None


def test_restore_skips_files_already_in_storage(drive, client):
    from app import drive_backup

    backed_up_install(drive, client)

    copy = sql("SELECT drive_id FROM backups")[0]["drive_id"]

    result = drive_backup.restore(force=True)

    assert result["files_downloaded"] == 0
    assert copy not in drive.downloads


def test_restore_refuses_to_overwrite_existing_items_without_force(drive, client):
    from app import drive_backup

    backed_up_install(drive, client)
    client.post("/api/items", json={"title": "Newer note", "body_html": "<p>mine</p>"})

    with pytest.raises(RuntimeError, match="--force"):
        drive_backup.restore()

    assert search(client, "newer") == ["Newer note"]


def test_forced_restore_replaces_the_database_and_keeps_the_old_one(drive, client, install, tmp_path):
    from app import drive_backup

    backed_up_install(drive, client)
    client.post("/api/items", json={"title": "Newer note", "body_html": "<p>mine</p>"})

    drive_backup.restore(force=True)

    assert search(client, "newer") == []
    assert search(client, "milk") == ["Remember the milk"]
    kept = sqlite3.connect(tmp_path / "install-a" / "recall.before-restore")
    assert ("Newer note",) in kept.execute("SELECT title FROM items").fetchall()


@pytest.mark.skipif(os.name == "nt", reason="Windows won't replace a file that is open, so there Harbour has to be stopped")
def test_the_kept_copy_has_changes_still_in_the_write_ahead_log(drive, client, install, tmp_path):
    """The server may be running, holding the database open, so recent changes haven't reached the main file."""
    from app import drive_backup
    from app.config import get_settings

    backed_up_install(drive, client)
    holder = sqlite3.connect(get_settings().db_path)
    holder.execute("PRAGMA wal_autocheckpoint = 0")
    holder.execute("SELECT 1 FROM items").fetchall()
    client.post("/api/items", json={"title": "Newer note", "body_html": "<p>mine</p>"})

    try:
        drive_backup.restore(force=True)
    finally:
        holder.close()

    kept = sqlite3.connect(tmp_path / "install-a" / "recall.before-restore")
    assert ("Newer note",) in kept.execute("SELECT title FROM items").fetchall()


def test_restore_waits_for_the_server_to_stop(drive, client, install, monkeypatch, capsys):
    from app import cli, drive_backup, in_use

    ran = []
    monkeypatch.setattr(drive_backup, "restore", lambda force: ran.append(force) or
                        {"snapshot": "s", "files_downloaded": 0, "files_failed": 0})
    monkeypatch.setattr("sys.argv", ["harbour", "restore"])
    with in_use.serving(), in_use.serving():
        with pytest.raises(SystemExit):
            cli.main()
    assert not ran and "Stop it first" in capsys.readouterr().err
    cli.main()
    assert ran == [False]


def test_restore_ignores_indexed_drive_files_when_checking_for_existing_items(drive, client, install):
    from app import drive_backup, drive_index

    backed_up_install(drive, client)
    install("install-b")
    connect_google()
    drive.add("a", "something in my drive")
    drive_index.sync()

    drive_backup.restore()

    assert search(client, "milk") == ["Remember the milk"]


def test_restore_without_a_backup_folder_fails_clearly(drive):
    from app import drive_backup
    from app.importers import gdrive

    connect_google()

    with pytest.raises(gdrive.DriveError, match="no Harbour backup"):
        drive_backup.restore()


def test_restore_with_no_snapshot_yet_fails_clearly(drive, client):
    from app import drive_backup
    from app.importers import gdrive

    connect_google()
    drive.create_folder("Harbour backup", None, drive_backup.APP_PROPS)
    drive_backup.folders()

    with pytest.raises(gdrive.DriveError, match="no database snapshot"):
        drive_backup.restore(force=True)


def test_backup_from_before_the_rename_is_still_used(drive, client):
    from app import drive_backup

    connect_google()
    old = drive.create_folder("Recall backup", None, drive_backup.APP_PROPS)
    old_id = old["id"] if isinstance(old, dict) else old

    assert drive_backup.folders()["root"] == old_id
    assert not any(f["name"] == "Harbour backup" for f in drive.files.values())


def test_cli_restore_reports_what_was_restored(drive, client, install, monkeypatch, capsys):
    from app import cli

    backed_up_install(drive, client)
    install("install-b")
    connect_google()
    monkeypatch.setattr(sys, "argv", ["recall", "restore"])

    cli.main()

    out = capsys.readouterr().out
    assert re.search(r"Restored recall-.*\.db\.gz and downloaded 1 files\.", out)
    assert search(client, "milk") == ["Remember the milk"]


def test_cli_restore_failure_exits_with_the_reason(drive, client, monkeypatch, capsys):
    from app import cli

    backed_up_install(drive, client)
    monkeypatch.setattr(sys, "argv", ["recall", "restore"])

    with pytest.raises(SystemExit) as exit_info:
        cli.main()

    assert exit_info.value.code == 1
    assert "already has" in capsys.readouterr().err


def test_cli_restore_force_flag_replaces_existing_install(drive, client, monkeypatch, capsys):
    from app import cli

    backed_up_install(drive, client)
    client.post("/api/items", json={"title": "Newer note", "body_html": "<p>mine</p>"})
    monkeypatch.setattr(sys, "argv", ["recall", "restore", "--force"])

    cli.main()

    assert "Restored" in capsys.readouterr().out
    assert search(client, "newer") == []


# ---------- trash ----------


def note(client, title, body="<p>x</p>", **extra):
    return client.post("/api/items", json={"title": title, "body_html": body, **extra}).json()["id"]


def test_trashed_note_leaves_search_and_returns_on_restore(client):
    item = note(client, "Boiler service", "<p>engineer on Thursday</p>", tags=["home"])
    assert search(client, "engineer") == ["Boiler service"]

    assert client.delete(f"/api/items/{item}").status_code == 204

    assert search(client, "engineer") == []
    assert client.get("/api/items", params={"tag": "home"}).json()["items"] == []
    assert [i["id"] for i in client.get("/api/items", params={"trashed": True}).json()["items"]] == [item]

    assert client.post(f"/api/items/{item}/restore").status_code == 204

    assert search(client, "engineer") == ["Boiler service"]
    assert client.get("/api/items", params={"trashed": True}).json()["items"] == []


def test_trashed_items_are_still_counted_in_stats_as_trash_only(client):
    keep = note(client, "keep")
    gone = note(client, "gone")
    client.delete(f"/api/items/{gone}")

    stats = client.get("/api/stats").json()

    assert stats["trashed"] == 1 and stats["all"] == 1
    assert client.get(f"/api/items/{keep}").status_code == 200


def test_trashing_keeps_the_stored_file_and_restoring_serves_it_again(client):
    from app.storage import get_storage

    item = make_item_with_file(client, "keep.txt", b"still here")
    file = sql("SELECT id, storage_key FROM files WHERE item_id = ?", item)[0]

    client.delete(f"/api/items/{item}")
    assert get_storage().exists(file["storage_key"])

    client.post(f"/api/items/{item}/restore")
    assert client.get(f"/api/files/{file['id']}/content").content == b"still here"


def test_permanent_delete_removes_item_search_entry_and_stored_files(client):
    from app.storage import get_storage

    item = make_item_with_file(client, "gone.txt", b"unique pomegranate text")
    file = sql("SELECT id, storage_key FROM files WHERE item_id = ?", item)[0]
    assert search(client, "pomegranate") == ["gone"]
    assert get_storage().exists(file["storage_key"])

    client.delete(f"/api/items/{item}")
    assert client.delete(f"/api/items/{item}", params={"permanent": True}).status_code == 204

    assert not get_storage().exists(file["storage_key"])
    assert client.get(f"/api/items/{item}").status_code == 404
    assert client.get(f"/api/files/{file['id']}/content").status_code == 404
    assert search(client, "pomegranate") == []
    assert sql("SELECT id FROM files") == []


def test_permanent_delete_removes_every_file_of_an_item(client):
    from app.db import transaction
    from app.items import store_file
    from app.storage import get_storage

    item = make_item_with_file(client, "doc.txt", b"original")
    with transaction() as c:
        store_file(c, item, "doc-searchable.pdf", b"%PDF-fake", PDF, role="searchable")
    keys = [r["storage_key"] for r in sql("SELECT storage_key FROM files WHERE item_id = ?", item)]
    assert len(keys) == 2

    client.delete(f"/api/items/{item}")
    client.delete(f"/api/items/{item}", params={"permanent": True})

    assert not any(get_storage().exists(k) for k in keys)


def test_permanent_delete_leaves_other_items_files_alone(client):
    from app.storage import get_storage

    doomed = make_item_with_file(client, "a.txt", b"aaa")
    safe = make_item_with_file(client, "b.txt", b"bbb")
    safe_key = sql("SELECT storage_key FROM files WHERE item_id = ?", safe)[0]["storage_key"]

    client.delete(f"/api/items/{doomed}")
    client.delete(f"/api/items/{doomed}", params={"permanent": True})

    assert get_storage().exists(safe_key)
    assert client.get(f"/api/items/{safe}").status_code == 200


def test_empty_trash_deletes_only_trashed_items_and_their_files(client):
    from app.storage import get_storage

    trashed_file = make_item_with_file(client, "t.txt", b"trashed")
    trashed_note = note(client, "Trashed note")
    kept_file = make_item_with_file(client, "k.txt", b"kept")
    kept_note = note(client, "Kept note")
    trashed_key = sql("SELECT storage_key FROM files WHERE item_id = ?", trashed_file)[0]["storage_key"]
    kept_key = sql("SELECT storage_key FROM files WHERE item_id = ?", kept_file)[0]["storage_key"]
    client.delete(f"/api/items/{trashed_file}")
    client.delete(f"/api/items/{trashed_note}")

    assert client.delete("/api/trash").status_code == 204

    assert client.get("/api/items", params={"trashed": True}).json()["items"] == []
    assert client.get(f"/api/items/{trashed_note}").status_code == 404
    assert client.get(f"/api/items/{trashed_file}").status_code == 404
    assert not get_storage().exists(trashed_key)
    assert get_storage().exists(kept_key)
    assert client.get(f"/api/items/{kept_note}").status_code == 200
    assert client.get(f"/api/items/{kept_file}").status_code == 200


def test_empty_trash_when_nothing_is_trashed_is_harmless(client):
    item = note(client, "Safe")

    assert client.delete("/api/trash").status_code == 204

    assert client.get(f"/api/items/{item}").status_code == 200


def test_backup_stops_on_a_network_outage_but_still_snapshots(drive, client, monkeypatch):
    import pytest
    import requests

    from app import drive_backup
    from app.importers import gdrive

    connect_google()
    for n in range(5):
        make_item_with_file(client, f"f{n}.txt", b"x%d" % n)
    real_upload, tries = gdrive.upload, []

    def flaky(name, data, mime, parent, props):
        if "file_id" in props:
            tries.append(name)
            raise requests.ConnectionError("network is down")
        return real_upload(name, data, mime, parent, props)

    monkeypatch.setattr(gdrive, "upload", flaky)
    with pytest.raises(requests.ConnectionError):
        drive_backup.run(force_snapshot=True)
    assert len(tries) == 3
    _, db_folder = backup_folders(drive)
    assert drive.names_in(db_folder)


def test_backup_skips_a_rejected_file_and_backs_up_the_rest(drive, client, monkeypatch):
    from app import drive_backup
    from app.importers import gdrive

    connect_google()
    names = [f"r{n}.txt" for n in range(5)]
    for name in names:
        make_item_with_file(client, name, name.encode())
    real_upload = gdrive.upload

    def picky(name, data, mime, parent, props):
        if "file_id" in props and not name.endswith("r4.txt"):
            raise gdrive.DriveError("Drive API 400: bad request")
        return real_upload(name, data, mime, parent, props)

    monkeypatch.setattr(gdrive, "upload", picky)
    drive_backup.run()
    files_folder, _ = backup_folders(drive)
    assert any(n.endswith("r4.txt") for n in drive.names_in(files_folder))


def test_a_revoked_token_raises_not_connected(install, monkeypatch):
    import pytest
    from google.auth.exceptions import RefreshError

    from app.db import kv_get, kv_set
    from app.importers import gdrive

    class Revoked:
        def request(self, *args, **kwargs):
            raise RefreshError("invalid_grant: Token has been expired or revoked.")

    monkeypatch.setattr(gdrive, "session", lambda: Revoked())
    kv_set("gdrive_error", None)
    with pytest.raises(gdrive.NotConnected):
        gdrive.call("GET", "/files")
    assert "Reconnect" in kv_get("gdrive_error")
    kv_set("gdrive_error", None)


def test_google_sign_in_being_down_is_retried_without_disconnecting(install, monkeypatch):
    import pytest
    from google.auth.exceptions import RefreshError

    from app.db import kv_get, kv_set
    from app.importers import gdrive

    class Busy:
        def request(self, *args, **kwargs):
            raise RefreshError("temporarily_unavailable", retryable=True)

    monkeypatch.setattr(gdrive, "session", lambda: Busy())
    kv_set("gdrive_error", None)
    with pytest.raises(gdrive.DriveError) as caught:
        gdrive.call("GET", "/files")
    assert gdrive.is_transient(caught.value) and kv_get("gdrive_error") is None


def test_a_failed_drive_sync_is_explained_in_settings(drive, monkeypatch):
    from app import drive_index
    from app.importers import gdrive

    def off(full):
        raise gdrive.DriveError("Drive API 403: Google Drive API has not been used in project 1 before or it is disabled")

    monkeypatch.setattr(drive_index, "_sync", off)
    with pytest.raises(gdrive.DriveError):
        drive_index.sync()
    assert drive_index.status()["error"]["text"].startswith("The Google Drive API is turned off")

    monkeypatch.setattr(drive_index, "_sync", lambda full: None)
    drive_index.sync()
    assert drive_index.status()["error"] is None


def test_google_errors_read_as_plain_words():
    from app.importers import gdrive

    assert gdrive.explain("DriveError: Drive API 404: File not found: abc")["text"] == "File not found: abc"
    assert gdrive.explain("Drive API 429: Rate Limit Exceeded")["text"].startswith("Google Drive asked Harbour to slow")
    assert gdrive.explain("Max retries exceeded with url")["text"].startswith("Couldn't reach Google")
    assert gdrive.explain("Drive API 403: The user's storageQuotaExceeded")["link"] == "https://one.google.com/storage"


def test_downloads_are_written_to_disk_as_they_arrive_and_stop_at_the_limit(tmp_path, monkeypatch):
    from app.importers import gdrive

    class Reply:
        def iter_content(self, size):
            yield from (b"a" * 10, b"b" * 10, b"c" * 10)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(gdrive, "call", lambda *a, **k: Reply())
    dest = tmp_path / "file"
    gdrive.download_to("x", dest, 100)
    assert dest.read_bytes() == b"a" * 10 + b"b" * 10 + b"c" * 10
    assert gdrive.download("x", 100) == dest.read_bytes()
    with pytest.raises(gdrive.DriveError):
        gdrive.download_to("x", dest, 25)


def test_a_folder_left_out_drops_its_files_and_keeps_them_out_until_brought_back(drive, client):
    from app import drive_index

    connect_google()
    drive.add("work", "Work", FOLDER)
    drive.add("old", "Archive", FOLDER, parent="work")
    drive.add("a", "minutes.txt", parent="old", data=b"quarterly heron budget")
    drive.add("b", "plan.txt", data=b"heron garden plan")
    drive_index.sync()
    drain()
    assert sorted(search(client, "heron")) == ["minutes", "plan"]

    assert client.put("/api/drive/folders/work/left-out", json={"left_out": True}).json() == {"dropped": 1}
    assert search(client, "heron") == ["plan"]
    assert browse("work")["left_out"] == "on" and browse("old")["left_out"] == "inherited"

    drive.add("c", "notes.txt", parent="old", data=b"heron notes")
    drive_index.sync()
    drive_index.sync(full=True)
    drain()
    assert search(client, "heron") == ["plan"]

    client.put("/api/drive/folders/work/left-out", json={"left_out": False})
    drain()
    assert sorted(search(client, "heron")) == ["minutes", "notes", "plan"]
    assert browse("work")["left_out"] is None


def test_removing_an_attachment_takes_its_text_out_of_the_note(client):
    from app.storage import get_storage

    item = note(client, "Kitchen")
    client.post(f"/api/items/{item}/attachments", files=[
        ("files", ("quote.txt", b"worktop granite", "text/plain")),
        ("files", ("plan.txt", b"cupboard hinges", "text/plain")),
    ])
    drain()
    files = client.get(f"/api/items/{item}").json()["files"]
    assert [f["processed"] for f in files] == [True, True]
    assert search(client, "granite") == ["Kitchen"]

    quote = next(f for f in files if f["filename"] == "quote.txt")
    key = sql("SELECT storage_key FROM files WHERE id = ?", quote["id"])[0]["storage_key"]
    assert get_storage().exists(key)
    assert client.delete(f"/api/files/{quote['id']}").status_code == 204

    got = client.get(f"/api/items/{item}").json()
    assert [f["filename"] for f in got["files"]] == ["plan.txt"]
    assert "granite" not in got["extracted_text"] and "hinges" in got["extracted_text"]
    assert search(client, "granite") == []
    assert client.delete(f"/api/files/{quote['id']}").status_code == 404
    assert not get_storage().exists(key)


def test_a_document_takes_text_and_more_files(client):
    doc = client.post("/api/upload", files=[("files", ("receipt.txt", b"boiler parts", "text/plain"))]).json()["ids"][0]
    drain()
    client.patch(f"/api/items/{doc}", json={"body_html": "<p>claim on warranty</p>"})
    client.post(f"/api/items/{doc}/attachments", files=[("files", ("page2.txt", b"labour invoice", "text/plain"))])
    drain()
    got = client.get(f"/api/items/{doc}").json()
    assert got["kind"] == "document" and len(got["files"]) == 2
    assert search(client, "warranty") == search(client, "labour") == [got["title"]]


# ---------- Drive unticked while it is being read ----------


def test_unticking_drive_during_a_scan_stops_it_and_leaves_nothing(drive, client, monkeypatch):
    from app import drive_index
    from app.db import kv_get
    from app.importers import gdrive

    for i in range(3):
        drive.add(f"f{i}", f"report {i}.txt", TEXT, data=b"quarterly figures")
    real = drive_index.upsert
    ticked = gdrive.service_on

    def unticked_midway(c, f):
        # As if the box were unticked now, while this page is being saved.
        monkeypatch.setattr(gdrive, "service_on", lambda service, account=None: service != "drive" and ticked(service, account))
        real(c, f)

    monkeypatch.setattr(drive_index, "upsert", unticked_midway)
    drive_index.sync()

    assert sql("SELECT id FROM drive_files") == []
    assert sql("SELECT id FROM items WHERE source = 'drive'") == []
    assert sql("SELECT id FROM jobs WHERE type = 'drive_text' AND status = 'pending'") == []
    assert kv_get("drive_page_token") is None
    # Unticked, a queued sync does nothing.
    monkeypatch.setattr(drive_index, "upsert", real)
    drive_index.sync()
    assert sql("SELECT id FROM drive_files") == []
    monkeypatch.setattr(gdrive, "service_on", ticked)


def test_text_read_while_drive_is_unticked_is_not_kept(drive, client, monkeypatch):
    from app import drive_index
    from app.db import kv_set

    drive.add("a", "minutes.txt", TEXT, data=b"We agreed to repaint the zebra crossing.")
    drive_index.sync()
    item_id = sql("SELECT item_id FROM drive_files WHERE id = 'a'")[0]["item_id"]
    row = drive_index.file_for_item(item_id)
    real = drive_index.fetch_text

    def unticked_while_reading(r):
        kv_set("drive_off", "1")
        drive_index.forget()
        return real(r)

    monkeypatch.setattr(drive_index, "fetch_text", unticked_while_reading)
    drive_index._extract_text(row, item_id, force=False)
    assert search(client, "zebra") == []
    assert sql("SELECT id FROM items WHERE source = 'drive'") == []
    kv_set("drive_off", None)


def names_of(client, *ids):
    r = client.get("/api/drive/names", params={"id": ids})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_link_shows_the_name_of_its_file(client, drive, monkeypatch):
    from app.importers import gdrive

    connect_google()
    drive.add("indexed-file-1", "House plan.pdf", "application/pdf")
    client.post("/api/drive/sync")
    drain()
    # Shared by someone after the last sync, so only Drive knows it.
    drive.add("shared-file-22", "School trip", "application/vnd.google-apps.document")
    asked = []
    real = gdrive.get_json
    monkeypatch.setattr(gdrive, "get_json", lambda path, **kw: asked.append(path) or real(path, **kw))
    expected = {
        "indexed-file-1": {"name": "House plan.pdf", "mime": "application/pdf"},
        "shared-file-22": {"name": "School trip", "mime": "application/vnd.google-apps.document"},
        "nobody-knows-33": None,
    }
    assert names_of(client, *expected) == expected
    assert names_of(client, *expected) == expected
    assert asked == ["/files/shared-file-22", "/files/nobody-knows-33"], "each is asked about once, the indexed one never"


def test_a_file_drive_could_not_be_asked_about_is_asked_again(client, drive, monkeypatch):
    from app.importers import gdrive

    assert names_of(client, "shared-file-44") == {}, "Drive isn't connected yet"
    connect_google()
    drive.add("shared-file-44", "School trip")
    real = gdrive.get_json

    def busy(path, **kw):
        raise gdrive.DriveError("Drive API 503: backend error")

    monkeypatch.setattr(gdrive, "get_json", busy)
    assert names_of(client, "shared-file-44") == {}
    monkeypatch.setattr(gdrive, "get_json", real)
    assert names_of(client, "shared-file-44")["shared-file-44"]["name"] == "School trip"


def test_only_ids_that_could_be_files_are_looked_up(client, drive):
    connect_google()
    assert client.get("/api/drive/names", params={"id": "../about?x=1"}).status_code == 422
