"""Each notebook has a drawing of what its title is about on its front: from the words in the title at once, then chosen by
the AI, unless someone chooses one or gives it a photo."""

import io
import re
from pathlib import Path

from app import notebook_covers
from app.db import transaction
from PIL import Image
from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401


def _jpeg(colour="red", size=(1600, 900)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "JPEG")
    return buf.getvalue()


def _notebook(client, name):
    return next(n for n in client.get("/api/notebooks").json() if n["name"] == name)


def _make(client, name):
    return client.post("/api/notebooks", json={"name": name}).json()["id"]


def _ai(monkeypatch, choices: dict[str, list[str]]):
    """An AI that chooses by title. Returns what it was asked."""
    asked = []

    def ask_json(*, content, **_kw):
        asked.append(content)
        numbered = re.findall(r"^(\d+)\. (.+)$", content, re.M)
        return {"covers": [{"notebook": int(n), "drawings": choices.get(name, ["page"])} for n, name in numbered]}

    monkeypatch.setattr(notebook_covers.ai, "available", lambda: True)
    monkeypatch.setattr(notebook_covers.ai, "ask_json", ask_json)
    return asked


def _queued() -> int:
    with transaction() as c:
        n = c.execute("SELECT COUNT(*) FROM jobs WHERE type = 'notebook_cover' AND status = 'pending'").fetchone()[0]
        c.execute("DELETE FROM jobs WHERE type = 'notebook_cover'")
    return n


def test_the_app_can_draw_every_drawing_there_is_to_choose():
    source = Path(__file__).parents[2] / "frontend/src/pages/notebooks/drawings.tsx"
    drawn = re.findall(r"^  (\w+): \(", source.read_text(), re.M)
    assert sorted(drawn) == sorted(notebook_covers.DRAWINGS)


def test_a_title_alone_gives_a_drawing():
    assert notebook_covers.from_title("Food & Drink") == ["food", "drink"]
    assert notebook_covers.from_title("12 Quay Street Flat (40 notes)") == ["house"]
    assert notebook_covers.from_title("Travelling") == ["suitcase"]
    assert notebook_covers.from_title("Zyx") == ["page"]


def test_new_notebooks_however_made_get_the_drawing_the_ai_chooses(client, monkeypatch):
    from app import items

    asked = _ai(monkeypatch, {"FT": ["briefcase", "laptop"], "Garden": ["plant"], "Odd": ["unicorn"]})
    _queued()
    ft = _make(client, "FT")
    client.post("/api/items", json={"title": "Sprint planning", "body_html": "<p>x</p>", "notebook_id": ft})
    with transaction() as c:
        # As imports do.
        items.ensure_notebook(c, "Garden")
        items.ensure_notebook(c, "Odd")
    assert _notebook(client, "FT")["cover_pending"]
    # One job sees to them all.
    assert _queued() == 1
    notebook_covers.job(None, {})

    assert _notebook(client, "FT")["drawing"] == ["briefcase", "laptop"]
    assert _notebook(client, "Garden")["drawing"] == ["plant"]
    # Something that can't be drawn leaves what the title gives.
    assert _notebook(client, "Odd")["drawing"] == ["page"]
    assert "Sprint planning" in asked[0]
    assert not _notebook(client, "FT")["cover_pending"]


def test_notebooks_made_without_an_ai_wait_for_one(client, monkeypatch):
    _make(client, "Mystery")
    _queued()
    notebook_covers.job(None, {})
    assert not notebook_covers.queue_missing()
    _ai(monkeypatch, {"Mystery": ["key"]})
    assert notebook_covers.queue_missing() and _queued() == 1
    notebook_covers.job(None, {})
    assert _notebook(client, "Mystery")["drawing"] == ["key"]


def test_a_new_name_gets_a_new_drawing_unless_one_was_chosen_by_hand(client, monkeypatch):
    _ai(monkeypatch, {"Cat": ["paw"], "Bike rides": ["bike"]})
    nb = _make(client, "Cat")
    notebook_covers.job(None, {})
    client.patch(f"/api/notebooks/{nb}", json={"name": "Bike rides"})
    notebook_covers.job(None, {})
    assert _notebook(client, "Bike rides")["drawing"] == ["bike"]

    assert client.put(f"/api/notebooks/{nb}/cover", json={"drawing": "star"}).status_code == 204
    client.patch(f"/api/notebooks/{nb}", json={"name": "Cat"})
    notebook_covers.job(None, {})
    assert _notebook(client, "Cat")["drawing"] == ["star"]
    assert client.put(f"/api/notebooks/{nb}/cover", json={"drawing": "unicorn"}).status_code == 422
    assert client.put("/api/notebooks/none/cover", json={"drawing": "star"}).status_code == 404


def test_a_photo_can_be_given_and_removed(client):
    nb = _make(client, "Holidays")
    up = client.post(f"/api/notebooks/{nb}/cover", files={"photo": ("me.jpg", _jpeg())})
    assert up.status_code == 204
    photo = client.get(_notebook(client, "Holidays")["cover"])
    assert photo.headers["content-type"] == "image/jpeg"
    assert max(Image.open(io.BytesIO(photo.content)).size) == 1200

    bad = client.post(f"/api/notebooks/{nb}/cover", files={"photo": ("x.txt", b"not a picture")})
    assert bad.status_code == 422

    assert client.delete(f"/api/notebooks/{nb}/cover").status_code == 204
    shown = _notebook(client, "Holidays")
    assert shown["cover"] is None and shown["drawing"] == ["suitcase"]
    assert client.get(f"/api/notebooks/{nb}/cover").status_code == 404

    # Choosing a drawing puts it in the photo's place.
    client.post(f"/api/notebooks/{nb}/cover", files={"photo": ("me.jpg", _jpeg())})
    client.put(f"/api/notebooks/{nb}/cover", json={"drawing": "plane"})
    shown = _notebook(client, "Holidays")
    assert shown["cover"] is None and shown["drawing"] == ["plane"]


def test_deleting_a_notebook_trashes_its_notes_and_drops_its_photo(client):
    from app.storage import get_storage

    nb = client.post("/api/notebooks", json={"name": "Old projects"}).json()
    note = client.post("/api/items", json={"title": "Kept", "body_html": "<p>Kept</p>", "notebook_id": nb["id"]}).json()
    client.post(f"/api/notebooks/{nb['id']}/cover", files={"photo": ("p.jpg", _jpeg())})
    assert get_storage().exists(f"notebooks/{nb['id']}.jpg")
    assert client.patch(f"/api/notebooks/{nb['id']}", json={"name": "Past projects"}).json()["name"] == "Past projects"

    assert client.delete(f"/api/notebooks/{nb['id']}").status_code == 204
    assert not get_storage().exists(f"notebooks/{nb['id']}.jpg")
    gone = client.get(f"/api/items/{note['id']}").json()
    assert gone["trashed_at"] and gone["notebook_id"] is None
    assert client.get(f"/api/notebooks/{nb['id']}/cover").status_code == 404
