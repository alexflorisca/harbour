import importlib.util
import os
import re
import time
import zlib

import numpy as np
import pytest
from fastapi.testclient import TestClient

# Words that mean the same thing share a dimension, so the fake model "understands" these synonyms.
CONCEPTS = {
    "boiler": "heating", "heating": "heating", "radiator": "heating",
    "warranty": "guarantee", "guarantee": "guarantee",
    "car": "vehicle", "vehicle": "vehicle", "motor": "vehicle",
    "insurance": "insurance", "policy": "insurance", "cover": "insurance",
}
DIM = 256


def fake_embed(texts):
    out = np.zeros((len(texts), DIM), dtype=np.float32)
    for row, text in enumerate(texts):
        text = text.removeprefix("Represent this sentence for searching relevant passages: ")
        for word in re.findall(r"[a-z]+", text.lower()):
            out[row, zlib.crc32(CONCEPTS.get(word, word).encode()) % DIM] += 1
        norm = np.linalg.norm(out[row])
        if norm:
            out[row] /= norm
    return out


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app import embeddings
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("semantic"))
    os.environ["HARBOUR_AI"] = "off"
    os.environ["HARBOUR_APP_TOKEN"] = ""
    os.environ["HARBOUR_STORAGE_BACKEND"] = "local"
    os.environ["HARBOUR_AUTO_TITLES"] = "off"
    os.environ["HARBOUR_SEMANTIC_MIN_SCORE"] = "0.2"
    os.environ["HARBOUR_SEMANTIC_MARGIN"] = "1"
    os.environ["HARBOUR_SEMANTIC"] = "local"
    get_settings.cache_clear()
    mp = pytest.MonkeyPatch()
    mp.setattr(embeddings, "semantic_available", lambda: True)
    mp.setattr(embeddings, "embed", fake_embed)
    mp.setattr(embeddings, "ready", lambda: True)
    embeddings.invalidate()
    from app.db import init_db
    from app.main import app
    from app.worker import worker

    from app.search.vocabulary import vocabulary

    # The app's lifespan (MCP session manager) can only run once per process, and test_app.py already ran it.
    init_db()
    vocabulary().reset()
    worker.start()
    try:
        yield TestClient(app)
    finally:
        worker.stop()
    mp.undo()
    embeddings.invalidate()
    get_settings.cache_clear()


def wait_jobs(timeout=30):
    from app.db import connect

    deadline = time.time() + timeout
    while time.time() < deadline:
        with connect() as c:
            if not c.execute("SELECT 1 FROM jobs WHERE status IN ('pending', 'running')").fetchone():
                return
        time.sleep(0.1)
    raise AssertionError("background jobs never finished")


def note(client, title, body):
    return client.post("/api/items", json={"title": title, "body_html": f"<p>{body}</p>"}).json()["id"]


def ids(client, q, **params):
    return [i["id"] for i in client.get("/api/items", params={"q": q, **params}).json()["items"]]


def test_finds_items_by_meaning_not_just_words(client):
    boiler = note(client, "Boiler paperwork", "Ten year warranty from the installer, registered online")
    car = note(client, "Car insurance renewal", "Policy renews in March, cover includes breakdown")
    wait_jobs()

    hits = client.get("/api/items", params={"q": "heating guarantee"}).json()["items"]
    assert hits[0]["id"] == boiler
    assert hits[0]["match"] == "meaning"
    assert "warranty" in hits[0]["snippet"]
    assert car not in [h["id"] for h in hits]

    assert ids(client, "vehicle", semantic=False) == []
    assert ids(client, "vehicle")[0] == car


def test_items_matching_both_ways_rank_first(client):
    both = note(client, "Radiator bleed key", "Heating engineer left the radiator key in the drawer")
    wait_jobs()
    hits = client.get("/api/items", params={"q": "radiator"}).json()["items"]
    assert hits[0]["id"] == both
    assert hits[0]["match"] == "both"


def test_an_edited_note_waits_before_it_is_embedded_again_but_a_new_one_does_not(client, monkeypatch):
    from app import items
    from app.db import connect

    monkeypatch.setattr(items, "EDIT_EMBED_DELAY_SECONDS", 30)
    item = note(client, "Shopping", "Milk and eggs")
    with connect() as c:
        # Whatever its status: the worker may have picked it up already.
        assert c.execute("SELECT run_after FROM jobs WHERE type = 'embed' AND item_id = ?",
                         (item,)).fetchone()["run_after"] is None
    wait_jobs()
    client.patch(f"/api/items/{item}", json={"body_html": "<p>Milk, eggs and bread</p>"})
    with connect() as c:
        assert c.execute("SELECT run_after FROM jobs WHERE type = 'embed' AND item_id = ? AND status = 'pending'",
                         (item,)).fetchone()["run_after"]
    with connect() as c:
        c.execute("UPDATE jobs SET run_after = NULL WHERE type = 'embed'")
    wait_jobs()


def test_edits_are_re_embedded_and_trash_leaves_results(client):
    item = note(client, "Shopping", "Milk and eggs")
    wait_jobs()
    assert item not in ids(client, "motor guarantee")

    client.patch(f"/api/items/{item}", json={"body_html": "<p>Motor warranty documents</p>"})
    wait_jobs()
    assert item in ids(client, "vehicle guarantee")

    client.delete(f"/api/items/{item}")
    assert item not in ids(client, "vehicle guarantee")
    client.post(f"/api/items/{item}/restore")
    wait_jobs()
    assert item in ids(client, "vehicle guarantee")

    # Edits patch the loaded index in place; it should match one loaded from scratch.
    from app import embeddings

    client.patch(f"/api/items/{item}", json={"body_html": "<p>Motor warranty documents and the car policy</p>"})
    wait_jobs()
    matrix, item_ids, idxs = embeddings._load_index()
    live = sorted(zip(item_ids, idxs, map(tuple, matrix[:].round(4))))
    embeddings.invalidate()
    matrix, item_ids, idxs = embeddings._load_index()
    assert live == sorted(zip(item_ids, idxs, map(tuple, matrix[:].round(4))))


def test_unchanged_items_are_not_re_embedded(client):
    from app import embeddings
    from app.db import connect

    item = note(client, "Radiator valve", "Thermostatic valve size 15mm")
    wait_jobs()
    calls = []
    original = embeddings.embed
    embeddings.embed = lambda texts: calls.append(texts) or original(texts)
    try:
        embeddings.embed_item(item)
    finally:
        embeddings.embed = original
    assert calls == []
    with connect() as c:
        assert c.execute("SELECT COUNT(*) FROM chunks WHERE item_id = ?", (item,)).fetchone()[0] == 1


def test_an_edit_re_embeds_only_the_passages_it_changed(client, monkeypatch):
    from app import embeddings
    from app.db import connect

    paragraphs = [f"Day {n}: walked the coast path past cove {n} and counted {n} seals on the rocks." * 3 for n in range(12)]
    item = note(client, "Walking log", "".join(f"<p>{p}</p>" for p in paragraphs))
    wait_jobs()
    with connect() as c:
        before = {embeddings.unpack_text(r["text"]): r["vec"] for r in c.execute(
            "SELECT text, vec FROM chunks WHERE item_id = ?", (item,))}
    assert len(before) >= 3

    calls = []
    real = embeddings.embed
    monkeypatch.setattr(embeddings, "embed", lambda texts: calls.append(texts) or real(texts))
    client.patch(f"/api/items/{item}", json={"body_html": "".join(f"<p>{p}</p>" for p in paragraphs + ["Day 12: rain."])})
    embeddings.embed_item(item)
    assert len(calls) == 1 and len(calls[0]) <= 2 and "rain" in calls[0][-1]
    with connect() as c:
        rows = c.execute("SELECT text, vec FROM chunks WHERE item_id = ? ORDER BY idx", (item,)).fetchall()
    kept = [r for r in rows if embeddings.unpack_text(r["text"]) in before]
    assert len(kept) == len(rows) - len(calls[0]) >= 2
    assert all(r["vec"] == before[embeddings.unpack_text(r["text"])] for r in kept)

    # A new title changes every passage's input, so all are embedded again.
    calls.clear()
    client.patch(f"/api/items/{item}", json={"title": "Coast walking log"})
    embeddings.embed_item(item)
    assert sum(len(x) for x in calls) == len(rows)


def test_filters_apply_to_meaning_matches(client):
    nb = client.post("/api/notebooks", json={"name": "Home"}).json()["id"]
    filed = client.post("/api/items", json={"title": "Heating service", "body_html": "<p>Annual boiler check</p>",
                                            "notebook_id": nb}).json()["id"]
    wait_jobs()
    assert ids(client, "radiator", notebook_id=nb) == [filed]


def test_chunking_splits_long_text_with_overlap():
    from app.embeddings import CHUNK_CHARS, chunk_text

    paragraphs = [f"Paragraph {i} " + "word " * 60 for i in range(30)]
    chunks = chunk_text("\n\n".join(paragraphs))
    assert len(chunks) > 1
    assert all(len(ch) <= CHUNK_CHARS + 400 for ch in chunks)
    assert "Paragraph 0" in chunks[0] and "Paragraph 29" in chunks[-1]
    assert chunk_text("   ") == []


class FakeStream:
    def __init__(self, text, captured, kwargs):
        self._text = text
        captured.append(kwargs)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    @property
    def text_stream(self):
        yield from (self._text[i:i + 5] for i in range(0, len(self._text), 5))

    def get_final_message(self):
        from types import SimpleNamespace

        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=self._text)])


def test_ask_answers_from_relevant_items_with_citations(client, monkeypatch):
    import json
    from types import SimpleNamespace

    from app import ask

    target = note(client, "Car insurance certificate", "Policy number ZX-42, renews 14 March, cover is comprehensive")
    wait_jobs()
    captured = []
    fake = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(
        stream=lambda **kw: FakeStream("It renews on 14 March [1].", captured, kw))))
    monkeypatch.setattr(ask.ai, "client", lambda: fake)
    monkeypatch.setattr(ask, "mode", lambda: "claude")
    monkeypatch.setattr(ask.ask_plan, "make", lambda question, history: None)

    r = client.post("/api/ask", json={"question": "when does my vehicle policy renew?"})
    assert r.status_code == 200
    events = [(e.split("\n")[0][7:], json.loads(e.split("\n")[1][6:])) for e in r.text.strip().split("\n\n")]
    # Planning the searches says so first; with no plan, the question is searched as it is.
    events = [e for e in events if e[0] != "status"]
    kinds = [k for k, _ in events]
    assert kinds[0] == "sources" and kinds[-1] == "done"
    sources = events[0][1]
    assert target in [s["id"] for s in sources[:2]]
    assert "".join(d for k, d in events if k == "text") == "It renews on 14 March [1]."
    assert events[-1][1] == {"cited": [1], "people": []}
    prompt = captured[0]["messages"][-1]["content"]
    assert "ZX-42" in prompt and "when does my vehicle policy renew?" in prompt


def test_follow_up_questions_search_with_the_earlier_question():
    from app.ask import retrieval_query

    history = [{"role": "user", "content": "car insurance"}, {"role": "assistant", "content": "Renews March [1]."}]
    assert retrieval_query("how much is it?", history) == "car insurance how much is it?"


def test_related_items_are_close_in_meaning(client):
    a = note(client, "Boiler warranty card", "Heating system guarantee for ten years")
    b = note(client, "Radiator guarantee", "Heating radiator warranty from the plumber")
    banana = note(client, "Banana bread", "Flour sugar eggs bananas")
    wait_jobs()
    related = [r["id"] for r in client.get(f"/api/items/{a}/related").json()]
    assert b in related and banana not in related and a not in related


def test_written_before_finds_the_same_subject_and_nothing_else(client):
    old = note(client, "Kayak rental 2025", "Paddles and buoyancy aids from Riverside hire in June")
    note(client, "Bike rental", "Mountain bikes from Trailhead in August")
    note(client, "Banana bread", "Flour sugar eggs bananas")
    new = note(client, "Kayak rental", "Riverside hire paddles and buoyancy aids again in June")
    untitled = note(client, "", "Riverside hire paddles and buoyancy aids again in June")
    wait_jobs()
    assert [i["id"] for i in client.get(f"/api/items/{new}/written-before").json()] == [old]
    assert client.get(f"/api/items/{untitled}/written-before").json() == []


GARDEN = (
    "Tomato seedlings potted on into the greenhouse beds, compost mulch around the courgettes, "
    "runner beans up the canes, slug pellets by the lettuce, watering every evening in the dry spell, "
    "netting over the strawberries against the blackbirds"
)


def allotment(client):
    """A notebook with three alike notes in it, to file others next to."""
    garden = client.post("/api/notebooks", json={"name": "Garden"}).json()["id"]
    for week in ("one", "two", "three"):
        client.post("/api/items", json={
            "title": f"Allotment week {week}", "body_html": f"<p>{GARDEN} week {week}</p>",
            "notebook_id": garden, "tags": ["allotment"],
        })
    wait_jobs()
    return garden


def test_new_items_file_themselves_next_to_similar_ones(client):
    from app import autofile

    autofile.start_point()
    garden = allotment(client)

    new = note(client, "Allotment week four", GARDEN + " week four")
    short = note(client, "Allotment", "Beans")
    wait_jobs()
    item = client.get(f"/api/items/{new}").json()
    assert item["notebook_id"] == garden
    assert item["tags"] == [], "tags are the person's own, or from auto_tags"
    assert client.get(f"/api/items/{short}").json()["notebook_id"] is None

    # Moving it out again sticks: a later edit re-embeds it but doesn't refile it.
    client.patch(f"/api/items/{new}", json={"notebook_id": "", "body_html": f"<p>{GARDEN} week four, frost</p>"})
    wait_jobs()
    assert client.get(f"/api/items/{new}").json()["notebook_id"] is None
    suggested = client.get(f"/api/items/{new}/suggestions").json()
    assert suggested["notebook"]["id"] == garden


def test_items_from_before_auto_filing_are_only_suggested(client):
    from app.db import connect, kv_get, kv_set

    garden = allotment(client)
    mark = kv_get("autofile_after_rowid")
    with connect() as c:
        # Put the start point past the next item, as if it had been saved before auto-filing existed.
        kv_set("autofile_after_rowid", str(c.execute("SELECT MAX(rowid) FROM items").fetchone()[0] + 1))
    try:
        old = note(client, "Old allotment note", GARDEN + " last year")
        wait_jobs()
    finally:
        kv_set("autofile_after_rowid", mark)
    assert client.get(f"/api/items/{old}").json()["notebook_id"] is None
    s = client.get(f"/api/items/{old}/suggestions").json()
    assert s["notebook"] == {"id": garden, "name": "Garden", "score": s["notebook"]["score"], "sure": True}
    listed = {r["item"]["id"]: r for r in client.get("/api/suggestions").json()}
    assert listed[old]["notebook"]["id"] == garden


BEEKEEPING = (
    "Checked the hive frames for brood and queen cells, added a super for the honey flow, smoked the entrance gently, "
    "treated for varroa mites with oxalic acid, swarm traps hung in the orchard, wax foundation ordered for spring"
)


def test_unfiled_items_that_belong_together_are_offered_a_new_notebook(client):
    from app import autofile

    titles = ["Beehive inspection May", "Beehive inspection June", "Beehive inspection July"]
    made = [note(client, t, f"{BEEKEEPING} {t}") for t in titles]
    note(client, "Dentist appointment", "Check-up booked for the molar filling on Tuesday")
    wait_jobs()
    groups = autofile.new_notebooks()
    hive = [g for g in groups if set(made) <= {i["id"] for i in g["items"]}]
    assert hive and hive[0]["name"] == "Beehive Inspection"
    assert client.get("/api/suggestions/notebooks").json()[0]["name"]


def test_sample_notes_only_go_into_an_empty_library(client):
    from app import demo

    note(client, "Existing note", "Something already saved")
    assert client.post("/api/demo").status_code == 409
    with pytest.raises(RuntimeError):
        demo.seed()


def test_a_clear_match_drops_the_run_of_weaker_ones(monkeypatch):
    from app import embeddings

    def results(scores):
        matrix = np.array([[s, (1 - s * s) ** 0.5] for s in scores], dtype=np.float32)
        monkeypatch.setattr(embeddings, "_load_index", lambda: (matrix, [f"i{k}" for k in range(len(scores))],
                                                                [0] * len(scores)))
        monkeypatch.setattr(embeddings, "query_vector", lambda q: np.array([1, 0], dtype=np.float32))
        return [i for i, _, _ in embeddings.search("q")]

    assert results([0.66, 0.56, 0.56, 0.55, 0.55]) == ["i0"]
    # Too few weaker ones to call a run, so they stay.
    assert results([0.64, 0.57]) == ["i0", "i1"]
    assert results([0.66, 0.64, 0.63, 0.62]) == ["i0", "i1", "i2", "i3"]


def test_after_commit_runs_only_once_committed(client):
    from app.db import after_commit, transaction

    ran = []
    with transaction() as c:
        after_commit(c, lambda: ran.append("kept"))
        assert ran == []
    assert ran == ["kept"]
    with pytest.raises(RuntimeError):
        with transaction() as c:
            after_commit(c, lambda: ran.append("rolled back"))
            raise RuntimeError
    assert ran == ["kept"]


def test_held_vectors_rank_as_float32_and_take_in_place_edits(monkeypatch):
    from app import embeddings

    rng = np.random.default_rng(0)
    m = rng.standard_normal((300, 64)).astype(np.float32)
    m /= np.linalg.norm(m, axis=1, keepdims=True)
    ix = embeddings._Index()
    monkeypatch.setattr(embeddings, "_ix", lambda: ix)
    embeddings._set(ix, m.astype(np.float16), [f"i{n}" for n in range(300)], [0] * 300)
    held = ix.loaded[0]
    q = m[7] + 0.2 * m[8]
    q /= np.linalg.norm(q)
    got, want = embeddings.scores(held, q), m @ q
    assert got.dtype == np.float32 and np.abs(got - want).max() < 2e-3
    assert np.argsort(-got)[:2].tolist() == np.argsort(-want)[:2].tolist()
    # An edited item's row is overwritten in place, and the next search sees it.
    held[3] = m[7]
    assert embeddings.scores(held, m[7])[3] > 0.99
    assert np.abs(held[3] - m[7]).max() < 2e-2
    # Rebuilt after items come and go, the kept rows stay as they were and new ones follow them.
    if isinstance(held, embeddings.Quantized):
        rebuilt = held.kept(np.array([5, 9]), m[:1])
        assert np.array_equal(rebuilt[:2], held[[5, 9]]) and np.abs(rebuilt[2] - m[0]).max() < 2e-2


@pytest.mark.skipif(not __import__("app.mlx_bert", fromlist=["usable"]).usable(), reason="needs MLX")
def test_mlx_bert_matches_pytorch():
    torch = pytest.importorskip("torch")
    from transformers import BertConfig, BertForSequenceClassification, BertModel

    from app.mlx_bert import Bert

    config = BertConfig(vocab_size=50, hidden_size=32, num_hidden_layers=2, num_attention_heads=4,
                        intermediate_size=64, max_position_embeddings=40, num_labels=1)
    torch.manual_seed(0)
    ids = torch.randint(1, 50, (3, 12))
    mask = torch.ones_like(ids)
    mask[1, 8:] = 0
    types = torch.zeros_like(ids)
    types[:, 6:] = 1
    encoder = BertModel(config).eval()
    with torch.no_grad():
        want = encoder(input_ids=ids, attention_mask=mask, token_type_ids=types).last_hidden_state[:, 0].numpy()
    got = Bert(encoder).cls(ids.numpy(), mask.numpy(), types.numpy())
    assert np.abs(got - want).max() < 2e-2
    scorer = BertForSequenceClassification(config).eval()
    with torch.no_grad():
        want = scorer(input_ids=ids, attention_mask=mask, token_type_ids=types).logits[:, 0].numpy()
    got = Bert(scorer, classifier=True).score(ids.numpy(), mask.numpy(), types.numpy())
    assert np.abs(got - want).max() < 2e-2


def test_weights_at_unaligned_addresses_are_copied_before_cpu_use():
    torch = pytest.importorskip("torch")
    from app.weights import aligned

    layer = torch.nn.Linear(4, 3)
    raw = bytearray(2 + 12 * 4)
    raw[2:] = layer.weight.detach().numpy().tobytes()
    # As a weight sits when Transformers maps a safetensors file whose header leaves it two bytes past a boundary.
    unaligned = torch.frombuffer(raw, dtype=torch.float32, offset=2).view(3, 4)
    assert unaligned.data_ptr() % 4
    expected = layer.weight.detach().clone()
    layer.weight.data = unaligned
    aligned(layer)
    assert layer.weight.data_ptr() % 64 == 0
    assert torch.equal(layer.weight, expected)


def test_only_the_most_recently_searched_indexes_stay_loaded(monkeypatch):
    from app import embeddings, tenant

    monkeypatch.setattr(embeddings, "MAX_LOADED", 2)
    monkeypatch.setattr(embeddings, "_recent", embeddings.OrderedDict())
    made = {}
    monkeypatch.setattr(tenant, "key", lambda: current[0])
    current = [""]
    for who in ("a", "b", "c"):
        current[0] = who
        ix = made[who] = embeddings._Index()
        ix.loaded = ("matrix", [], [])
        with embeddings._index_lock:
            embeddings._used(ix)
    assert made["a"].loaded is None and made["b"].loaded and made["c"].loaded


def test_chunks_are_stored_packed_and_older_rows_still_work(client):
    from app import embeddings
    from app.db import connect, transaction

    item = note(client, "Radiator service", "The radiator in the hall was bled and the heating checked")
    wait_jobs()
    with connect() as c:
        text, vec = c.execute("SELECT text, vec FROM chunks WHERE item_id = ?", (item,)).fetchone()
    assert isinstance(text, bytes)
    if importlib.util.find_spec("mlx"):  # What vectors are packed with; without it they stay float16.
        assert len(vec) < DIM * 2
    assert "radiator in the hall" in embeddings.chunk(item, 0)
    assert np.allclose(embeddings.vector(vec), fake_embed([embeddings.unpack_text(text)])[0],
                       atol=0.01)

    # A row as stored before packing: float16 vector, plain text.
    with transaction() as c:
        c.execute("UPDATE chunks SET text = ?, vec = ? WHERE item_id = ?",
                  (embeddings.unpack_text(text), embeddings.vector(vec).astype(np.float16).tobytes(), item))
    embeddings.invalidate()
    assert ids(client, "radiator hall bled")[0] == item
    assert "radiator in the hall" in embeddings.chunk(item, 0)

    assert embeddings.pack_old_chunks() >= 1
    with connect() as c:
        assert c.execute("SELECT count(*) FROM chunks WHERE typeof(text) = 'text'").fetchone()[0] == 0
    embeddings.invalidate()
    assert ids(client, "radiator hall bled")[0] == item
    assert embeddings.pack_old_chunks() == 0


def test_background_embedding_runs_items_together_and_a_bad_one_fails_alone(client, monkeypatch):
    from app import embeddings, worker as w
    from app.db import connect, transaction

    # Whatever earlier tests left waiting runs first; background record indexing can hold it up for a moment.
    wait_jobs()
    w.worker.hold(60, "test")
    try:
        made = [note(client, f"Grouped note {n}", f"Lighthouse keeper journal entry {n}") for n in range(4)]
        with transaction() as c:
            c.execute(f"UPDATE jobs SET priority = -2 WHERE type = 'embed' AND item_id IN ({','.join('?' * 4)})", made)
        calls = []
        real = embeddings.embed
        # Only these notes' calls count: a background job (records, say) may embed its own text meanwhile.
        monkeypatch.setattr(embeddings, "embed", lambda texts: (
            calls.append(len(texts)) if any("Lighthouse" in t for t in texts) else None) or real(texts))
        assert w.run_once()
        assert len(calls) == 1 and calls[0] == 4
        with connect() as c:
            assert c.execute(f"SELECT count(*) FROM jobs WHERE type = 'embed' AND status = 'done' AND item_id IN ({','.join('?' * 4)})",
                             made).fetchone()[0] == 4

        bad = [note(client, f"Fragile note {n}", f"Shipwreck salvage report {n}") for n in range(3)]
        with transaction() as c:
            c.execute(f"UPDATE jobs SET priority = -2 WHERE type = 'embed' AND item_id IN ({','.join('?' * 3)})", bad)

        def picky(texts):
            if any("report 1" in t for t in texts):
                raise ValueError("can't take this one")
            return real(texts)

        monkeypatch.setattr(embeddings, "embed", picky)
        assert w.run_once()
        with connect() as c:
            states = dict(c.execute(f"SELECT item_id, status FROM jobs WHERE type = 'embed' AND item_id IN ({','.join('?' * 3)})", bad).fetchall())
        assert states[bad[0]] == "done" and states[bad[2]] == "done" and states[bad[1]] in ("pending", "failed")
    finally:
        w.worker.hold(0, "test")
        wait_jobs()


def test_a_search_while_the_model_loads_gets_keyword_results_and_asks_again(client, monkeypatch):
    from app import embeddings

    note(client, "Boiler warranty", "Five year cover on parts")
    wait_jobs()
    woken = []
    monkeypatch.setattr(embeddings, "ready", lambda: False)
    monkeypatch.setattr(embeddings, "wake", lambda: woken.append(1))
    r = client.get("/api/items", params={"q": "boiler warranty"}).json()
    assert "Boiler warranty" in [i["title"] for i in r["items"]] and r["meaning_pending"] and woken
    # Nothing to match by meaning in a half-typed word, so nothing to wait for.
    assert not client.get("/api/items", params={"q": "boi"}).json()["meaning_pending"]

    monkeypatch.setattr(embeddings, "ready", lambda: True)
    assert not client.get("/api/items", params={"q": "boiler warranty"}).json()["meaning_pending"]
