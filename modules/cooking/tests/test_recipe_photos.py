import os
import sys
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import worker
from app.modules.cooking.backend import photos

FAKE_MODEL = """
import sys
from PIL import Image

args = sys.argv[1:]
value = lambda flag: args[args.index(flag) + 1]
open(sys.argv[0] + ".prompt", "w").write(value("--prompt"))
Image.new("RGB", (int(value("--width")), int(value("--height"))), (200, 120, 40)).save(value("--output"))
"""

TYPED_RECIPE = """<h1>Leek and potato soup</h1><p>A winter soup.</p><h2>Ingredients</h2><ul>
<li>2 tbsp butter</li><li>3 large leeks, sliced</li><li>500g floury potatoes, peeled and diced</li>
<li>1.2 litres vegetable stock</li></ul><h2>Method</h2><ol><li>Melt the butter and soften the leeks for 10 minutes.</li>
<li>Add the potatoes and stock, simmer for 20 minutes, then blend.</li></ol>"""


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("recipe_photos"))
    os.environ.update(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="off",
                      HARBOUR_SEMANTIC="off")
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app
    from app.search.vocabulary import vocabulary

    init_db()
    vocabulary().reset()
    yield TestClient(app)
    get_settings.cache_clear()


class FakeClaude:
    asked: list = []

    class messages:
        @staticmethod
        def create(**kw):
            FakeClaude.asked.append(kw)
            return SimpleNamespace(content=[SimpleNamespace(
                type="text", text="Leek and potato soup, smooth and pale green, in a white bowl.")])


@pytest.fixture
def model(tmp_path, monkeypatch):
    from app import ai

    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "client", lambda: FakeClaude())
    script = tmp_path / "fake_model.py"
    script.write_text(FAKE_MODEL)
    monkeypatch.setenv("HARBOUR_RECIPE_PHOTO_COMMAND", f"{sys.executable} {script}")
    # No waiting for the recipe to go quiet.
    monkeypatch.setattr(photos, "QUIET", timedelta(seconds=-5))
    return script


def run_jobs():
    while worker.run_once():
        pass


def typed_recipe(client, title="Leek and potato soup", body=TYPED_RECIPE):
    return client.post("/api/items", json={"kind": "note", "title": title, "body_html": body,
                                           "tags": ["recipe"]}).json()


def test_a_typed_recipe_gets_a_photo_of_the_dish(client, model):
    note = typed_recipe(client)
    assert photos.tick()
    assert not photos.tick()  # one at a time
    run_jobs()
    body = client.get(f"/api/items/{note['id']}").json()["body_html"]
    assert body.startswith('<img src="/api/files/') and 'alt="Leek and potato soup"' in body
    prompt = model.with_suffix(".py.prompt").read_text()
    # Claude's description of the finished dish, not the ingredients, which get drawn raw beside it.
    assert "Leek and potato soup, smooth and pale green, in a white bowl. Served at home" in prompt
    assert "Melt the butter" in FakeClaude.asked[-1]["messages"][0]["content"]
    file_id = body.split("/api/files/")[1].split("/")[0]
    image = client.get(f"/api/files/{file_id}/content")
    assert image.headers["content-type"] == "image/jpeg"


def test_a_recipe_gets_one_go(client, model):
    note = typed_recipe(client, "Red lentil dal")
    photos.tick()
    run_jobs()
    # The person deleted the picture: it isn't made again.
    client.patch(f"/api/items/{note['id']}", json={"body_html": TYPED_RECIPE})
    assert note["id"] not in photos.candidates()


def test_empty_recipes_and_ones_with_photos_are_left_alone(client, model):
    blank = client.post("/api/recipes").json()
    pictured = typed_recipe(client, "Pictured soup", '<img src="https://x.example/a.jpg">' + TYPED_RECIPE)
    plain = client.post("/api/items", json={"kind": "note", "title": "Not a recipe", "body_html": TYPED_RECIPE}).json()
    todo = photos.candidates()
    assert not {blank["id"], pictured["id"], plain["id"]} & set(todo)


def test_nothing_happens_without_an_image_model(client, monkeypatch):
    monkeypatch.setenv("HARBOUR_RECIPE_PHOTO_COMMAND", "no-such-image-model")
    monkeypatch.setattr(photos, "QUIET", timedelta(seconds=-5))
    typed_recipe(client, "Chickpea curry")
    assert photos.command() is None and not photos.tick()


def test_without_claude_recipes_wait(client, model, monkeypatch):
    from app import ai

    typed_recipe(client, "Kitchari")
    monkeypatch.setattr(ai, "available", lambda: False)
    assert not photos.tick()
