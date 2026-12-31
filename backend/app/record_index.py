"""Search records by meaning: every record (calendar event, task, transaction...) is embedded with the same model as
notes, so "sunnies" finds "Buy sunglasses" and "VW garage" finds "Car service". The index is refreshed in the
background (job "index_records"); only records whose text changed are embedded again."""

import hashlib
import logging
import threading

import numpy as np

from . import embeddings, tenant
from .db import connect, kv_set, transaction

log = logging.getLogger(__name__)

EMBED_BATCH = 64
# Cosine similarity a record needs to count as a meaning match, and how far behind the best one it may be.
# Measured on a real library (Dec 2026): the right record ranked first in 8 of 10 misses, at 0.53-0.83; 0.58
# keeps "a new dentist" (0.60) and "the chiropractor" (0.61) without letting in much else.
MIN_SIMILARITY = 0.58
WITHIN_BEST = 0.08
MOST = 8


def _text(r: dict) -> str:
    """What is embedded: the record's kind and title, and the start of its detail."""
    from .ask import RECORD_KINDS

    return f"{RECORD_KINDS.get(r['kind'], r['kind'])}: {r['title']}\n{(r.get('text') or '')[:400]}"


def _digest(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:16]


def refresh() -> int:
    """Bring the index up to date with every provider's records; returns how many were embedded."""
    from . import records

    current: dict[str, tuple[dict, str]] = {}
    failed = False
    for name, provider in records._providers():
        try:
            for r in provider([]):
                current[f"{r['kind']}:{r['id']}"] = (r, _text(r))
        except Exception:  # noqa: BLE001 - one provider failing leaves the others
            log.exception("record index: %s failed", name)
            failed = True
    with connect() as c:
        kept = c.execute("SELECT key, digest, link FROM record_index").fetchall()
    have = {row["key"]: row["digest"] for row in kept}
    semantic = embeddings.semantic_available()
    stale = [k for k, (_, text) in current.items() if have.get(k) != _digest(text)]
    # After a failure nothing is dropped, so a provider that failed this time keeps what it had.
    gone = [] if failed else [k for k in have if k not in current]
    embedded = 0
    for start in range(0, len(stale), EMBED_BATCH):
        batch = stale[start:start + EMBED_BATCH]
        texts = [current[k][1] for k in batch]
        vecs = embeddings.pack(embeddings.embed(texts)) if semantic else [None] * len(batch)
        with transaction() as c:
            c.executemany(
                "INSERT OR REPLACE INTO record_index (key, kind, id, title, date, link, text, digest, vec) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(k, current[k][0]["kind"], current[k][0]["id"], current[k][0]["title"], current[k][0].get("date"),
                  current[k][0].get("link"), current[k][0].get("text") or "", _digest(current[k][1]), v)
                 for k, v in zip(batch, vecs, strict=True)])
        embedded += len(batch) if semantic else 0
    # What a record says is unchanged, but it opens somewhere else now.
    moved = [(current[r["key"]][0].get("link"), r["key"]) for r in kept
             if r["key"] in current and r["digest"] == _digest(current[r["key"]][1]) and r["link"] != current[r["key"]][0].get("link")]
    if moved:
        with transaction() as c:
            c.executemany("UPDATE record_index SET link = ? WHERE key = ?", moved)
    if gone:
        with transaction() as c:
            c.executemany("DELETE FROM record_index WHERE key = ?", [(k,) for k in gone])
    if stale or gone or moved:
        _cache().clear()
    from .db import now

    kv_set("records_indexed_at", now())
    return embedded


class _Cache:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.rows: list[dict] | None = None
        self.matrix: np.ndarray | None = None

    def clear(self) -> None:
        with self.lock:
            self.rows, self.matrix = None, None

    def get(self) -> tuple[list[dict], np.ndarray | None]:
        with self.lock:
            if self.rows is None:
                with connect() as c:
                    found = c.execute("SELECT kind, id, title, date, link, text, vec FROM record_index "
                                      "WHERE vec IS NOT NULL").fetchall()
                self.rows = [{k: r[k] for k in ("kind", "id", "title", "date", "link", "text")} for r in found]
                self.matrix = np.vstack([embeddings.vector(r["vec"]) for r in found]).astype(np.float32) if found else None
            return self.rows, self.matrix


def _cache() -> _Cache:
    return tenant.state("record_index", _Cache)


def similarities(text: str) -> dict[tuple, float]:
    """Every indexed record's similarity to `text`, by (kind, id); empty when meaning search isn't ready."""
    if not embeddings.semantic_available():
        return {}
    rows, matrix = _cache().get()
    if matrix is None:
        return {}
    sims = matrix @ embeddings.query_vector(text).astype(np.float32)
    return {(r["kind"], r["id"]): float(v) for r, v in zip(rows, sims, strict=True)}


def by_meaning(text: str, most: int = MOST) -> list[dict]:
    """Records closest in meaning to `text`, each with its `similarity`; empty when meaning search isn't ready."""
    if not embeddings.semantic_available():
        return []
    rows, matrix = _cache().get()
    if matrix is None:
        return []
    vec = embeddings.query_vector(text).astype(np.float32)
    sims = matrix @ vec
    order = np.argsort(-sims)[:most]
    if not len(order) or sims[order[0]] < MIN_SIMILARITY:
        return []
    best = float(sims[order[0]])
    return [{**rows[i], "similarity": float(sims[i])} for i in order
            if sims[i] >= MIN_SIMILARITY and sims[i] >= best - WITHIN_BEST]
