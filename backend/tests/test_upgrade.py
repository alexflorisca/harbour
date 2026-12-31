"""Opening a library made by an older Harbour. The ones in tests/libraries were made by those versions of the code,
from the first onwards: each holds a pinned note in a notebook, a trashed note and an uploaded file."""

import gzip
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_drive_and_trash import install  # noqa: F401

LIBRARIES = sorted((Path(__file__).parent / "libraries").glob("*.db.gz"))


def columns(path) -> dict[str, set[str]]:
    with sqlite3.connect(path) as c:
        tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {t: {r[1] for r in c.execute(f'PRAGMA table_info("{t}")')} for t in tables}


@pytest.fixture(params=LIBRARIES, ids=lambda p: p.name.removesuffix(".db.gz"))
def upgraded(request, install):  # noqa: F811
    """A library left by an older version, started with this one."""
    from app.config import get_settings
    from app.db import init_db
    from app.jobs.indexing import keyword_reindex
    from app.main import app
    from app.search.vocabulary import vocabulary

    fresh = columns(get_settings().db_path)
    install("old")
    path = get_settings().db_path
    for f in path.parent.glob("recall.db*"):
        f.unlink()
    path.write_bytes(gzip.decompress(request.param.read_bytes()))
    init_db()
    keyword_reindex(None, {})
    vocabulary().reset()
    return TestClient(app), columns(path), fresh


def titles(client, **params):
    return [i["title"] for i in client.get("/api/items", params=params).json()["items"]]


def test_everything_in_it_is_still_there_and_can_be_found(upgraded):
    client, _, _ = upgraded
    assert set(titles(client)) == {"Boiler service", "lease"}
    assert titles(client, q="vaillant") == ["Boiler service"]
    assert titles(client, q="landlord") == ["lease"]
    assert titles(client, tag="home", pinned=True) == ["Boiler service"]
    assert titles(client, trashed=True) == ["Old shopping"]
    note = client.get("/api/items", params={"q": "vaillant"}).json()["items"][0]
    assert note["notebook_name"] == "House"
    assert "<b>Vaillant</b>" in client.get(f"/api/items/{note['id']}").json()["body_html"].replace("strong>", "b>")


def test_its_owner_is_not_welcomed_as_if_new(upgraded):
    client, _, _ = upgraded
    assert client.get("/api/settings").json()["welcomed"] is True


def test_it_can_be_written_to(upgraded):
    client, _, _ = upgraded
    note = client.get("/api/items", params={"q": "vaillant"}).json()["items"][0]["id"]
    edit = client.patch(f"/api/items/{note}", json={"body_html": "<p>Moved to Friday</p>", "icon": "🔧", "tags": ["home", "heating"]})
    assert edit.status_code == 200
    assert titles(client, q="friday", tag="heating") == ["Boiler service"] and titles(client, q="vaillant") == []
    assert client.post("/api/tasks", json={"text": "Bleed the radiators tomorrow #home !1"}).status_code == 201


def test_it_ends_with_the_tables_a_new_library_has(upgraded):
    """A column added to the schema but not to the migrations works in every new library, and breaks every old one."""
    _, after, fresh = upgraded
    missing = {t: sorted(cols - after.get(t, set())) for t, cols in fresh.items() if cols - after.get(t, set())}
    assert missing == {}


def test_starting_again_changes_nothing(upgraded):
    from app.config import get_settings
    from app.db import connect, init_db

    def rows():
        with connect() as c:
            return [tuple(r) for r in c.execute("SELECT * FROM items ORDER BY id")]
    client, after, _ = upgraded
    before = rows()
    init_db()
    assert rows() == before and columns(get_settings().db_path) == after
    assert titles(client, q="vaillant") == ["Boiler service"]
