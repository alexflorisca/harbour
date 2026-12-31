import threading

from app import idle


def test_idle_models_are_freed_but_not_while_in_use(monkeypatch):
    monkeypatch.setattr(idle, "_used", {})
    monkeypatch.setattr(idle, "_reaper", object())
    freed = []
    lock = threading.Lock()
    idle.used("a", lambda: freed.append("a") or True, lock)

    assert idle.free_idle(idle_seconds=60) == []

    with lock:
        assert idle.free_idle(idle_seconds=0) == []
    assert freed == []

    assert idle.free_idle(idle_seconds=0) == ["a"]
    assert freed == ["a"]
    assert idle.free_idle(idle_seconds=0) == []


def test_search_models_and_index_are_freed_when_idle_and_come_back(monkeypatch):
    import numpy as np

    from app import embeddings, rerank

    monkeypatch.setattr(idle, "_used", {})
    monkeypatch.setattr(idle, "_reaper", object())
    monkeypatch.setattr(embeddings, "_model", ("tokenizer", "model", "cpu"))
    monkeypatch.setattr(rerank, "_model", ("tokenizer", "model", "cpu"))
    ix = embeddings._Index()
    ix.loaded = (np.zeros((1, 4), np.float32), ["a"], [0])
    monkeypatch.setattr(embeddings, "_recent", embeddings.OrderedDict({"": ix}))
    with embeddings._model_lock:
        embeddings._load()
    rerank._load()
    idle.used("search index", embeddings._free_indexes, embeddings._index_lock)

    assert sorted(idle.free_idle(idle_seconds=0)) == ["embedding model", "reranking model", "search index"]
    assert embeddings._model is None and rerank._model is None and ix.loaded is None and not embeddings._recent

    started = []
    monkeypatch.setattr(embeddings, "semantic_available", lambda: True)
    monkeypatch.setattr(embeddings, "_last_wake", 0.0)
    monkeypatch.setattr(embeddings, "warm", lambda: started.append(1))
    embeddings.wake()
    import time

    deadline = time.monotonic() + 5
    while not started and time.monotonic() < deadline:
        time.sleep(0.01)
    assert started
