import io
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    from app.config import get_settings

    for key, value in {
        "HARBOUR_DATA_DIR": str(tmp_path), "HARBOUR_AI": "off", "HARBOUR_APP_TOKEN": "", "HARBOUR_STORAGE_BACKEND": "local",
        "HARBOUR_TRANSCRIPTION": "local", "HARBOUR_LAYOUT": "off", "HARBOUR_AUTO_TITLES": "off",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("HARBOUR_LOCAL_STORAGE_PATH", raising=False)
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app

    init_db()
    yield TestClient(app)
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No test reaches the internet: tests that want an answer patch these again."""
    import httpx

    from app.modules.plants.backend import sources

    def refuse(*_a, **_kw):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(sources.httpx, "get", refuse)
    monkeypatch.setattr(sources.httpx, "post", refuse)


def run_jobs():
    from app import worker

    while worker.run_once():
        pass


def jpeg(colour=(40, 120, 60)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (40, 30), colour).save(buf, "JPEG")
    return buf.getvalue()


class FakeResponse:
    def __init__(self, status: int, body: dict):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


PLANTNET = {"results": [
    {"score": 0.91, "species": {"scientificNameWithoutAuthor": "Monstera deliciosa", "commonNames": ["Swiss cheese plant"]}},
    {"score": 0.04, "species": {"scientificNameWithoutAuthor": "Epipremnum aureum", "commonNames": ["golden pothos"]}},
]}
DETAILS = {"id": 5, "scientific_name": ["Monstera deliciosa"], "watering": "Average",
           "watering_general_benchmark": {"value": "\"7-10\"", "unit": "days"}, "sunlight": ["part shade", "filtered shade"],
           "care_level": "Medium", "poisonous_to_pets": 1,
           "description": "A tropical climber with split leaves. It likes warmth. Grows tall indoors over many years."}


@pytest.fixture
def apis(monkeypatch):
    from app.modules.plants.backend import sources

    calls = []

    def post(url, **kw):
        calls.append(("post", url, kw["params"]))
        return FakeResponse(200, PLANTNET)

    def get(url, **kw):
        calls.append(("get", url, kw.get("params")))
        if url.endswith("/species-list"):
            return FakeResponse(200, {"data": [{"id": 5, "common_name": "Monstera"}]})
        return FakeResponse(200, DETAILS)

    monkeypatch.setattr(sources.httpx, "post", post)
    monkeypatch.setattr(sources.httpx, "get", get)
    return calls


def test_a_photo_is_named_cared_for_and_reminded(client, apis):
    assert client.put("/api/plants/keys", json={"plantnet": "pn", "perenual": "pe"}).json() == {"plantnet": True, "perenual": True}
    added = client.post("/api/plants", files={"photo": ("p.jpg", jpeg(), "image/jpeg")}).json()
    p = added["plant"]
    assert not added["duplicate"]
    assert (p["name"], p["scientific"], p["quantity"], p["named_by"], p["unsure"]) == (
        "Swiss cheese plant", "Monstera deliciosa", 1, "plantnet", False)
    assert p["candidates"] == [{"name": "Golden pothos", "scientific": "Epipremnum aureum", "score": 0.04}]
    assert p["care"] is None
    assert client.get(p["photo"]).headers["content-type"] == "image/jpeg"
    # Its drawing is there at once: a monstera's split leaves, each on a stalk.
    assert (p["look"]["habit"], p["look"]["leaf"]) == ("stalks", "split")
    assert apis[0][2]["api-key"] == "pn"

    run_jobs()
    [p] = client.get("/api/plants").json()
    care = p["care"]
    assert care["source"] == "perenual" and care["water_days"] == 7 and p["water_days"] == 7
    assert care["light"] == "Part shade or filtered light" and care["level"] == "Medium" and care["pets"] == "Harmful to pets"
    assert care["summary"] == "A tropical climber with split leaves. It likes warmth."
    [task] = client.get("/api/tasks", params={"list": "Plants"}).json()
    assert task["text"] == "Check and water: Swiss cheese plant" and task["repeat"] == "7d"
    assert p["next_check"] == task["due"]

    # Another photo of the same kind is discarded.
    again = client.post("/api/plants", files={"photo": ("p.jpg", jpeg((10, 90, 20)), "image/jpeg")}).json()
    assert again["duplicate"] and again["plant"]["id"] == p["id"] and again["plant"]["quantity"] == 1
    assert len(client.get("/api/plants").json()) == 1

    changed = client.patch(f"/api/plants/{p['id']}", json={"water_days": 10}).json()
    assert changed["water_days"] == 10 and changed["task_repeat"] == "10d"

    from datetime import date, timedelta

    w = client.post(f"/api/plants/{p['id']}/watered").json()
    assert w["last_watered"] == date.today().isoformat()
    assert w["next_check"] == (date.today() + timedelta(days=10)).isoformat()

    assert client.delete(f"/api/plants/{p['id']}").status_code == 204
    assert client.get("/api/plants").json() == []
    assert client.get("/api/tasks", params={"list": "Plants"}).json() == []


def test_without_keys_a_plant_is_named_by_hand_with_plain_care(client):
    p = client.post("/api/plants", files={"photo": ("p.jpg", jpeg(), "image/jpeg")}).json()["plant"]
    assert p["name"] == "New plant" and p["named_by"] is None
    assert p["look"] is None and p["photo"]
    run_jobs()
    assert client.get("/api/plants").json()[0]["care"] is None

    renamed = client.patch(f"/api/plants/{p['id']}", json={"name": "Peace lily"}).json()
    assert renamed["named_by"] == "you" and renamed["look"]["flower"] == "spathe"
    run_jobs()
    [p] = client.get("/api/plants").json()
    assert p["care"]["source"] == "basic" and p["water_days"] == 7
    [task] = client.get("/api/tasks", params={"list": "Plants"}).json()
    assert task["text"] == "Check and water: Peace lily"


def test_the_plant_on_its_watering_task_opens_it(client):
    fern = client.post("/api/plants", data={"name": "Boston fern"}).json()["plant"]["id"]
    run_jobs()

    def named(**params):
        return [(t["text"], [(t["text"][m["start"]:m["end"]], m["to"]) for m in t["mentions"]])
                for t in client.get("/api/tasks", params={"list": "Plants", **params}).json()]

    opens = f"/plants?plant={fern}"
    assert named() == [("Check and water: Boston fern", [("Boston fern", opens)])]
    client.post(f"/api/plants/{fern}/watered")
    assert all(found == [("Boston fern", opens)] for _, found in named(done=True))
    # A new name follows, and other words the person gave the task stay.
    [task] = client.get("/api/tasks", params={"list": "Plants"}).json()
    client.patch(f"/api/tasks/{task['id']}", json={"text": "Mist the Boston fern too"})
    client.patch(f"/api/plants/{fern}", json={"name": "Green fern"})
    assert named() == [("Mist the Green fern too", [("Green fern", opens)])]
    client.patch(f"/api/tasks/{task['id']}", json={"text": "Water it"})
    assert named() == [("Water it", [])]


def test_a_plant_named_after_an_at(client):
    fern = client.post("/api/plants", data={"name": "Boston fern"}).json()["plant"]["id"]
    client.post("/api/items", json={"title": "Fern care", "body_html": "<p>x</p>"})
    offered = client.get("/api/mentions", params={"q": "fer"}).json()
    opens = f"/plants?plant={fern}"
    assert [(o["name"], o.get("label")) for o in offered] == [("Fern care", None), ("Boston fern", "Plant")]
    assert offered[1]["to"] == opens
    task = client.post("/api/tasks", json={"text": "Repot @Boston fern, the fern"}).json()["id"]
    note = client.post("/api/items", json={"title": "Jobs", "body_html": f'<p><a href="{opens}">@Boston fern</a> fern</p>'}).json()["id"]

    def written():
        t = next(t for t in client.get("/api/tasks").json() if t["id"] == task)
        return t["text"], [m["to"] for m in t["mentions"]], client.get(f"/api/items/{note}").json()["body_html"]

    assert written()[:2] == ("Repot @Boston fern, the fern", [opens])
    client.patch(f"/api/plants/{fern}", json={"name": "Sword fern"})
    assert written() == ("Repot @Sword fern, the fern", [opens], f'<p><a href="{opens}">@Sword fern</a> fern</p>')
    client.delete(f"/api/plants/{fern}")
    assert written()[1] == []


def test_bad_input(client):
    assert client.post("/api/plants", data={"name": " "}).status_code == 422
    assert client.post("/api/plants", files={"photo": ("p.jpg", b"not a photo", "image/jpeg")}).status_code == 422
    assert client.patch("/api/plants/nope", json={"quantity": 2}).status_code == 404
    assert client.post("/api/plants/nope/watered").status_code == 404
    assert client.get("/api/plants/keys").json() == {"plantnet": False, "perenual": False}


def test_the_app_can_draw_every_look_there_is_to_choose():
    from app.modules.plants.backend import looks

    source = (Path(__file__).parents[1] / "frontend/drawing/look.ts").read_text()
    drawn = {group: re.findall(r"'(\w+)'", words) for group, words in re.findall(r"^  (\w+): \[(.*?)\]", source, re.M | re.S)}
    assert {g: sorted(w) for g, w in drawn.items()} == {g: sorted(w) for g, w in looks.WORDS.items()}
    # A look is written as a line of words, so none may stand in two groups, and every line must read.
    words = [w for group in looks.WORDS.values() for w in group]
    assert len(words) == len(set(words))
    for line in looks.KINDS.values():
        looks.look(line)
    assert set(looks.NAMES.values()) <= set(looks.KINDS)


@pytest.mark.parametrize(("name", "scientific", "drawn"), [
    ("Fiddle leaf fig", "Ficus lyrata", {"habit": "tree", "size": "large"}),
    ("Weeping fig", "Ficus benjamina 'Danielle'", {"habit": "tree", "size": "small"}),
    ("Spathiphyllum", "", {"flower": "spathe"}),
    ("My big Christmas cactus", "", {"habit": "trailing"}),
    ("String-of-pearls", "", {"leaf": "bead"}),
    ("Primrose", "Primula vulgaris", {"habit": "rosette"}),
    ("Variegated rubber plant", "Ficus elastica", {"habit": "stems", "marking": "edged"}),
    ("Something odd", "", {"habit": "stalks", "leaf": "oval", "flower": "none"}),
])
def test_a_kind_is_drawn_as_it_looks(name, scientific, drawn):
    from app.modules.plants.backend import looks

    found = looks.from_name(name, scientific)
    assert {g: found[g] for g in drawn} == drawn


def test_the_ai_describes_each_plant_once(client, monkeypatch):
    from app.modules.plants.backend import looks, plants, sources

    # Added while there was no AI: drawn from its kind, and described once there is one.
    client.post("/api/plants", data={"name": "Monstera"})
    run_jobs()
    asked = []

    def ask_json(*, content, **_kw):
        asked.append(content)
        usual = {g: next(iter(words)) for g, words in looks.WORDS.items()}
        found = [{**usual, "plant": int(n), "marking": "spotted",
                  # A word it can't draw is left as the kind has it.
                  "leaf": "wavy" if name == "Monstera" else "lobed"}
                 for n, name in re.findall(r"^(\d+)\. (.+)$", content, re.M)]
        return {"looks": [*found, {**usual, "plant": 99}]}

    monkeypatch.setattr(looks.ai, "available", lambda: True)
    monkeypatch.setattr(looks.ai, "ask_json", ask_json)
    monkeypatch.setattr(sources, "care", lambda *_: sources.basic_care())
    plants.start_library()
    run_jobs()
    [monstera] = client.get("/api/plants").json()
    assert (monstera["look"]["leaf"], monstera["look"]["marking"]) == ("split", "spotted")

    odd = client.post("/api/plants", data={"name": "Something odd"}).json()["plant"]
    assert odd["look"]["leaf"] == "oval"
    run_jobs()
    assert client.get("/api/plants").json()[1]["look"]["leaf"] == "lobed"
    plants.start_library()
    run_jobs()
    assert len(asked) == 2 and "Monstera" not in asked[1]

    # Another name asks for another look.
    client.patch(f"/api/plants/{odd['id']}", json={"name": "Aloe vera"})
    run_jobs()
    assert "Aloe vera" in asked[2]


def test_stock_photos_from_before_the_drawings_are_cleared_away(client):
    from app.db import transaction
    from app.modules.plants.backend import plants
    from app.storage import get_storage

    p = client.post("/api/plants", files={"photo": ("p.jpg", jpeg(), "image/jpeg")}, data={"name": "Peace lily"}).json()["plant"]
    key = f"plants/{p['id']}-picture.jpg"
    get_storage().put(key, io.BytesIO(jpeg()), "image/jpeg")
    with transaction() as c:
        c.execute("UPDATE plants SET picture_key = ?", (key,))
    plants.start_library()
    plants.start_library()
    with pytest.raises(FileNotFoundError):
        get_storage().read(key)
    # The person's own photo stays.
    assert client.get(p["photo"]).status_code == 200


def test_water_days_from_perenual():
    from app.modules.plants.backend.sources import _days, _light

    assert _days({"value": "\"7-10\"", "unit": "days"}, None) == 7
    assert _days({"value": "1", "unit": "week"}, None) == 7
    assert _days({"value": "Upgrade Plans To Premium", "unit": ""}, "Frequent") == 4
    assert _days(None, None) == 7
    assert _light(["Upgrade Plans To Premium"]) == ""


def test_a_fault_at_plantnet_or_perenual_reads_as_words(monkeypatch):
    import httpx

    from app.modules.plants.backend import sources

    def down(url, **_):
        return httpx.Response(500, text="oops", request=httpx.Request("GET", url))

    monkeypatch.setattr(sources.httpx, "get", down)
    monkeypatch.setattr(sources.httpx, "post", down)
    with pytest.raises(sources.Unavailable, match="Pl@ntNet isn't working right now"):
        sources.identify_plantnet(b"jpeg", "key")
    with pytest.raises(sources.Unavailable, match="Perenual isn't working right now"):
        sources._perenual("/species-list", "key", q="Monstera")


def test_watering_is_noted_by_saying_so(client):
    from datetime import date

    for name in ("Boston fern", "Spider plant"):
        client.post("/api/plants", data={"name": name})

    def heard(text):
        return client.post("/api/voice/plan", json={"text": text}).json()["actions"]

    assert {a["text"] for a in heard("I've watered all the plants")} == {"Boston fern", "Spider plant"}
    [action] = heard("I watered the fern")
    client.post("/api/voice/apply", json={"actions": [action]})
    watered = {p["name"]: p["last_watered"] for p in client.get("/api/plants").json()}
    assert watered == {"Boston fern": date.today().isoformat(), "Spider plant": None}


def test_ticking_its_task_counts_as_watering_it(client):
    from datetime import date

    client.post("/api/plants", data={"name": "Fern"})
    run_jobs()
    fern = client.get("/api/plants").json()[0]
    assert fern["last_watered"] is None
    client.patch(f"/api/tasks/{fern['task_id']}", json={"done": True})
    assert client.get("/api/plants").json()[0]["last_watered"] == date.today().isoformat()


def test_a_new_gap_moves_the_next_check_with_it(client):
    from datetime import date, timedelta

    client.post("/api/plants", data={"name": "Fern"})
    run_jobs()
    fern = client.get("/api/plants").json()[0]
    in_days = lambda n: (date.today() + timedelta(days=n)).isoformat()
    assert fern["next_check"] == in_days(7)
    assert client.patch(f"/api/plants/{fern['id']}", json={"water_days": 10}).json()["next_check"] == in_days(10)
    assert client.patch(f"/api/plants/{fern['id']}", json={"water_days": 3}).json()["next_check"] == in_days(3)
