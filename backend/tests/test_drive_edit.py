"""Working in Drive from Harbour, against the same in-memory Drive as test_drive_and_trash."""

import pytest
from test_drive_and_trash import (  # noqa: F401
    DOC, FOLDER, PDF, ROOT, browse, client, connect_google, drain, drive, install, search, sql, titles,
)

WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
THEIRS = "theirs-1"


@pytest.fixture
def editable(drive, client):  # noqa: F811
    """A Drive that Harbour may change, read into the index: a folder with a scan in it, and a Doc at the top."""
    from app import drive_index
    from app.importers import gdrive

    connect_google(scopes=[*gdrive.SCOPES, gdrive.DRIVE_SCOPE])
    drive.add("house", "House", FOLDER)
    drive.add("garden", "Garden", FOLDER)
    drive.add("scan", "roof_survey.pdf", PDF, parent="house", data=b"%PDF roof")
    drive.add("plan", "Plan", DOC)
    drive_index.sync()
    return drive


def item_of(drive_id):
    return sql("SELECT item_id FROM drive_files WHERE id = ?", drive_id)[0]["item_id"]


def in_folder(client, folder):  # noqa: F811
    page = client.get("/api/drive/browse", params={"folder": folder}).json()
    return sorted(f["name"] for f in page["folders"]) + sorted(i["title"] for i in page["items"])


def test_new_folders_and_uploads_show_at_once(editable, client):  # noqa: F811
    made = client.post("/api/drive/folders", json={"name": " Bills ", "folder": "house"}).json()
    added = client.post("/api/drive/upload", data={"folder": made["id"]}, files={"files": ("gas.txt", b"cubic metres")}).json()
    assert in_folder(client, "house") == ["Bills", "roof survey"]
    assert in_folder(client, made["id"]) == ["gas"]
    assert editable.data[added[0]["id"]] == b"cubic metres"
    # At the top when no folder is given.
    top = client.post("/api/drive/upload", files={"files": ("water.txt", b"litres")}).json()
    assert editable.files[top[0]["id"]]["parents"] == [ROOT]


def test_a_new_title_renames_the_file_and_keeps_its_ending(editable, client):  # noqa: F811
    client.patch(f"/api/items/{item_of('scan')}", json={"title": "Roof survey 2024"})
    drain()
    assert editable.files["scan"]["name"] == "Roof survey 2024.pdf"
    renamed = client.put("/api/drive/files/scan/name", json={"name": "Loft.pdf"}).json()
    assert renamed["name"] == "Loft.pdf" and in_folder(client, "house") == ["Loft"]


def test_moving_a_file_shows_it_in_its_new_folder(editable, client):  # noqa: F811
    moved = client.post("/api/drive/move", json={"ids": ["scan"], "folder": "garden"})
    assert moved.json() == {"were": {"scan": "house"}}
    assert editable.files["scan"]["parents"] == ["garden"]
    assert in_folder(client, "garden") == ["roof survey"] and in_folder(client, "house") == []


def test_a_folder_cannot_be_moved_into_itself(editable, client):  # noqa: F811
    inner = client.post("/api/drive/folders", json={"name": "Inner", "folder": "house"}).json()
    refused = client.post("/api/drive/move", json={"ids": ["house"], "folder": inner["id"]})
    assert refused.status_code == 403 and editable.files["house"]["parents"] == [ROOT]


def test_a_copy_lands_beside_the_file(editable, client):  # noqa: F811
    assert client.post("/api/drive/files/scan/copy").json()["name"] == "roof_survey (copy).pdf"
    assert len(in_folder(client, "house")) == 2


def test_trash_in_harbour_is_trash_in_drive_and_undo_brings_both_back(editable, client):  # noqa: F811
    from app import drive_index

    item = item_of("scan")
    client.patch(f"/api/items/{item}", json={"tags": ["roof"]})
    client.delete(f"/api/items/{item}")
    drain()
    assert editable.files["scan"]["trashed"]
    # Neither kind of sync takes it out of Harbour's trash.
    drive_index.sync()
    drive_index.sync(full=True)
    client.post(f"/api/items/{item}/restore")
    drain()
    assert not editable.files["scan"]["trashed"]
    assert client.get(f"/api/items/{item}").json()["tags"] == ["roof"] and in_folder(client, "house") == ["roof survey"]


def test_deleting_for_good_before_drive_heard_still_trashes_the_file(editable, client):  # noqa: F811
    item = item_of("scan")
    client.post("/api/items/bulk", json={"ids": [item], "action": "trash"})
    client.post("/api/items/bulk", json={"ids": [item], "action": "delete"})
    drain()
    assert editable.files["scan"]["trashed"] and sql("SELECT 1 FROM drive_files WHERE id = 'scan'") == []


def test_a_file_harbour_lets_go_of_is_not_trashed(editable, client):  # noqa: F811
    from app import drive_index

    item = item_of("scan")
    client.delete(f"/api/items/{item}")
    client.post(f"/api/items/{item}/restore")
    # Before Drive hears of it, Harbour stops keeping the folder.
    drive_index.leave_out("house", True)
    drain()
    assert not editable.files["scan"]["trashed"]


def test_lists_say_which_files_go_to_the_trash_in_drive_too(editable, client):  # noqa: F811
    listed = {i["id"]: i["drive"] for i in client.get("/api/items", params={"source": "drive"}).json()["items"]}
    assert listed[item_of("scan")]["can_edit"]


def test_only_a_new_title_renames_the_file(editable, client):  # noqa: F811
    from app.db import transaction

    item = item_of("scan")
    with transaction() as c:
        c.execute("UPDATE items SET title = 'What the surveyor found' WHERE id = ?", (item,))
    client.patch(f"/api/items/{item}", json={"title": "What the surveyor found", "pinned": True})
    drain()
    assert editable.files["scan"]["name"] == "roof_survey.pdf"


def test_only_files_harbour_made_can_be_deleted_for_good(editable):
    from app.importers import gdrive

    with pytest.raises(gdrive.DriveError):
        gdrive.delete_own("scan")
    assert "scan" in editable.files


def test_restoring_leaves_the_name_of_a_file_whose_title_was_written_for_it(editable, client):  # noqa: F811
    from app.db import transaction

    item = item_of("scan")
    with transaction() as c:
        c.execute("UPDATE items SET title = 'What the surveyor found' WHERE id = ?", (item,))
    client.delete(f"/api/items/{item}")
    client.post(f"/api/items/{item}/restore")
    drain()
    assert editable.files["scan"]["name"] == "roof_survey.pdf"


def test_an_account_harbour_may_only_read_is_left_alone(drive, client):  # noqa: F811
    from app import drive_index

    connect_google()
    drive.add("scan", "roof.pdf", PDF)
    drive_index.sync()
    client.delete(f"/api/items/{item_of('scan')}")
    drain()
    assert not drive.files["scan"]["trashed"]
    page = client.get("/api/drive/browse").json()
    assert page["reconnect"] and not page["can"]["add"]
    refused = client.post("/api/drive/folders", json={"name": "Letter"})
    assert refused.status_code == 403 and "Reconnect" in refused.json()["detail"]


def test_undoing_a_trashed_folder_keeps_what_harbour_knew_of_its_files(editable, client):  # noqa: F811
    item = item_of("scan")
    client.patch(f"/api/items/{item}", json={"tags": ["roof"]})
    client.put("/api/drive/folders/house/trashed", json={"trashed": True})
    assert editable.files["house"]["trashed"] and in_folder(client, "root") == ["Garden", "Plan"]
    client.put("/api/drive/folders/house/trashed", json={"trashed": False})
    assert in_folder(client, "root") == ["Garden", "House", "Plan"]
    assert client.get(f"/api/items/{item}").json()["tags"] == ["roof"]


def test_a_folder_undone_after_a_sync_forgot_it_is_read_again(editable, client):  # noqa: F811
    from app import drive_index

    client.put("/api/drive/folders/house/trashed", json={"trashed": True})
    drive_index.sync()
    assert search(client, "roof") == []
    client.put("/api/drive/folders/house/trashed", json={"trashed": False})
    drain()
    assert in_folder(client, "house") == ["roof survey"]


def test_files_others_shared_open_without_being_indexed(editable, client):  # noqa: F811
    editable.add(THEIRS, "Tour dates", parent=None, owned=False, data=b"Oslo in May")
    editable.add("their-folder", "Band", FOLDER, parent=None, owned=False)
    editable.add("their-photo", "stage.png", "image/png", parent="their-folder", owned=False)
    page = client.get("/api/drive/browse", params={"folder": "shared"}).json()
    assert [f["name"] for f in page["folders"]] == ["Band"]
    assert [(f["name"], f["owner"]) for f in page["files"]] == [("Tour dates", "Robin")]
    inside = client.get("/api/drive/browse", params={"folder": "their-folder"}).json()
    assert [f["name"] for f in inside["files"]] == ["stage.png"]
    assert [p["name"] for p in inside["path"]] == ["Shared with me", "Band"] and not inside["can"]["add"]
    found = client.get(f"/api/drive/files/{THEIRS}").json()
    assert found["owner"] == "Robin" and found["item_id"] is None and not found["can"]["edit"]
    assert [f["name"] for f in client.get("/api/drive/find", params={"q": "Tour"}).json()] == ["Tour dates"]
    assert client.put(f"/api/drive/files/{THEIRS}/name", json={"name": "Mine now"}).status_code == 403
    assert client.get("/api/drive/files/nobody-has-it").status_code == 404
    assert sql("SELECT 1 FROM drive_files WHERE id = ?", THEIRS) == []


def test_sharing_with_a_person_and_by_link(editable, client):  # noqa: F811
    at = "/api/drive/files/plan/sharing"
    editable.permissions["plan"] = [{"id": "me", "type": "user", "role": "owner", "emailAddress": "me@home.example"}]
    now = client.post(at, json={"email": "robin@example.com", "role": "reader"}).json()
    robin = next(p for p in now["people"] if p["email"] == "robin@example.com")
    now = client.put(f"{at}/people/{robin['id']}", json={"role": "writer"}).json()
    assert [p["role"] for p in now["people"]] == ["owner", "writer"] and now["link"] is None
    assert client.put(f"{at}/link", json={"role": "reader"}).json()["link"] == "reader"
    assert client.put(f"{at}/link", json={"role": "writer"}).json()["link"] == "writer"
    client.put(f"{at}/people/{robin['id']}", json={"role": None})
    now = client.put(f"{at}/link", json={"role": None}).json()
    assert now["link"] is None and [p["id"] for p in now["people"]] == ["me"]
    assert client.post(at, json={"email": "not an address", "role": "reader"}).status_code == 422


def pdf_of(*pages):
    import pymupdf

    doc = pymupdf.open()
    for text in pages:
        doc.new_page().insert_text((72, 72), text)
    return doc.tobytes()


def test_a_word_file_is_laid_out_by_google_and_the_copy_it_took_is_gone(editable, client):  # noqa: F811
    from app import drive_index

    editable.add("letter", "letter.docx", WORD, data=b"PK")
    editable.exports[("letter", PDF)] = pdf_of("Dear Robin", "Yours")
    drive_index.sync()
    had = set(editable.files)
    pages = client.get("/api/drive/files/letter/pages").json()
    assert pages["count"] == 2 and set(editable.files) == had
    drive_index.sync()
    assert titles(browse()) == ["Plan", "letter"]
    # Pages come from the copy kept here, not from Drive each time.
    editable.exports.clear()
    page = client.get("/api/drive/files/letter/pages/1", params={"v": pages["version"]})
    assert page.status_code == 200 and page.headers["content-type"] == "image/jpeg"
    assert client.get("/api/drive/files/letter/pages/2", params={"v": pages["version"]}).status_code == 404
    assert client.get("/api/drive/files/letter/pdf").content.startswith(b"%PDF")


def test_a_changed_file_is_laid_out_afresh(editable, client):  # noqa: F811
    editable.data["scan"] = pdf_of("one")
    assert client.get("/api/drive/files/scan/pages").json()["count"] == 1
    editable.modify("scan", data=pdf_of("one", "two"))
    assert client.get("/api/drive/files/scan/pages").json()["count"] == 2


def test_the_permission_to_change_drive_takes_in_reading_it(install):  # noqa: F811
    from app.importers import gdrive

    connect_google(scopes=[gdrive.DRIVE_SCOPE])
    assert gdrive.connected() and gdrive.can_edit() and gdrive.can_backup()
