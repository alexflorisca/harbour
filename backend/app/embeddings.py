"""Meaning-based search: items are split into chunks, embedded locally, and matched by cosine similarity."""

import hashlib
import importlib.util
import logging
import re
import sqlite3
import threading
from collections import OrderedDict
import time
from typing import NamedTuple

import numpy as np

from .config import get_settings
from .hf import local_first
from .weights import aligned
from . import idle, tenant
from .db import connect, placeholders, transaction
from .vectors import Quantized, is_packed, pack, pack_text, read_all, scores, unpack_text, vector

log = logging.getLogger(__name__)

CHUNK_CHARS = 1000
CHUNK_OVERLAP = 150
# About a million characters: a whole book, so a passage near its end can be found by meaning. Every passage is
# held in memory and compared on each search, which is what keeps this from being higher.
MAX_CHUNKS = 1200
# bge models expect this prefix on queries (not on passages) for retrieval.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

LENGTH_BUCKETS = (32, 64, 128, 192, 256, 384, 512)

_model = None
_model_lock = threading.Lock()


class _Index:
    """One person's loaded vectors, and the items whose rows in them are out of date (see refresh_item)."""

    def __init__(self) -> None:
        self.loaded: tuple["np.ndarray | Quantized", list[str], list[int]] | None = None
        self.dirty: set[str] = set()


def _ix() -> _Index:
    return tenant.state("embeddings_index", _Index)


_index_lock = threading.Lock()
# Each library's index is a few hundred MB, so only the most recently searched few stay loaded; another loads
# again (a second or two) on its next search.
MAX_LOADED = 3
_recent: "OrderedDict[object, _Index]" = OrderedDict()


def _used(ix: _Index) -> None:
    """Notes a search of this library's index, unloading the least recently searched beyond MAX_LOADED. Called with
    _index_lock held."""
    k = tenant.key()
    _recent[k] = ix
    _recent.move_to_end(k)
    while len(_recent) > MAX_LOADED:
        _, old = _recent.popitem(last=False)
        old.loaded = None
        old.dirty.clear()


def semantic_available() -> bool:
    return get_settings().semantic != "off"


# A model that failed to load isn't tried again for this long, so searches fall back to keywords at once
# instead of each waiting on the same failure.
RETRY_LOAD_SECONDS = 300
_load_failed: float | None = None


def _free_model() -> bool:
    global _model
    loaded, _model = _model is not None, None
    return loaded


def _free_indexes() -> bool:
    loaded = bool(_recent)
    for ix in _recent.values():
        ix.loaded = None
        ix.dirty.clear()
    _recent.clear()
    return loaded


def _load():
    global _model, _load_failed
    idle.used("embedding model", _free_model, _model_lock)
    if _model is None:
        if _load_failed is not None and time.monotonic() - _load_failed < RETRY_LOAD_SECONDS:
            raise RuntimeError("the embedding model failed to load a moment ago")
        try:
            return _load_model()
        except Exception:
            _load_failed = time.monotonic()
            raise
    return _model


def _load_model():
    global _model
    if _model is None:
        import torch
        from transformers import AutoModel, AutoTokenizer

        from . import mlx_bert

        name = get_settings().embed_model
        device = "mlx" if mlx_bert.usable() else "mps" if torch.backends.mps.is_available() else "cpu"
        log.info("loading embedding model %s on %s", name, device)
        tokenizer = local_first(AutoTokenizer.from_pretrained, name)
        if device == "mlx":
            _model = (tokenizer, mlx_bert.Bert(local_first(AutoModel.from_pretrained, name)), device)
            return _model
        model = aligned(local_first(AutoModel.from_pretrained, name)).to(device)
        if device == "mps":
            # Half precision is faster on Apple GPUs; vectors match full precision to a cosine of 0.9997.
            model = model.half()
        model.eval()
        _model = (tokenizer, model, device)
    return _model


_warming = threading.Event()


def ready() -> bool:
    """Whether a search can match by meaning without waiting for the model or the index to load. A model that just
    failed to load counts as ready: the search fails at once and falls back to keywords."""
    if _load_failed is not None and time.monotonic() - _load_failed < RETRY_LOAD_SECONDS:
        return True
    return _model is not None and _ix().loaded is not None


def warm() -> None:
    """Load the model and index ahead of the first search, which would otherwise wait several seconds."""
    _warming.set()
    try:
        # One input per length a query is likely to need, so the first real searches don't pay for compiling.
        for words in (1, 30):
            embed([QUERY_PREFIX + "warm " * words])
        _load_index()
    except Exception:
        log.exception("couldn't warm up meaning search")
    finally:
        _warming.clear()


# A search waiting for the model holds this, and background embedding takes it before each batch, so a search
# waits for at most one batch rather than a whole long document.
_query_first = threading.Lock()
_urgent = threading.local()


def _embed_with_model(texts: list[str]) -> np.ndarray:
    with _model_lock:
        tokenizer, model, device = _load()
    # Batches are padded to their longest text, so texts of like length go together: one long passage would
    # otherwise double the work for the fifteen short ones beside it.
    sizes = [len(ids) for ids in tokenizer(texts, truncation=True, max_length=512)["input_ids"]] if len(texts) > 1 else [0]
    order = sorted(range(len(texts)), key=sizes.__getitem__)
    out = []
    for start in range(0, len(order), 16):
        group = [texts[i] for i in order[start:start + 16]]
        if not getattr(_urgent, "on", False):
            with _query_first:
                pass
        with _model_lock:
            longest = max(len(ids) for ids in tokenizer(group, truncation=True, max_length=512)["input_ids"])
            # Padding to a few fixed lengths keeps the GPU from compiling a new kernel for every input length,
            # which costs 100-200 ms the first time each length is seen.
            length = next(b for b in LENGTH_BUCKETS if b >= longest)
            if device == "mlx":
                batch = tokenizer(group, padding="max_length", truncation=True, max_length=length, return_tensors="np")
                # CLS pooling, as the bge models are trained for.
                vecs = model.cls(batch["input_ids"], batch["attention_mask"], batch.get("token_type_ids"))
                out.append(vecs / np.linalg.norm(vecs, axis=1, keepdims=True))
                continue
            import torch

            batch = tokenizer(group, padding="max_length", truncation=True, max_length=length, return_tensors="pt").to(device)
            with torch.no_grad():
                vecs = model(**batch).last_hidden_state[:, 0]
            out.append(torch.nn.functional.normalize(vecs, dim=-1).float().cpu().numpy())
    if not out:
        return np.zeros((0, 0), dtype=np.float32)
    vectors = np.empty_like(np.concatenate(out))
    vectors[order] = np.concatenate(out)
    return vectors


def _embed_now(texts: list[str]) -> np.ndarray:
    """embed() ahead of any background embedding waiting for the model."""
    with _query_first:
        _urgent.on = True
        try:
            return embed(texts)
        finally:
            _urgent.on = False


_last_wake = 0.0


def wake() -> None:
    """Run the model once so the GPU, which sleeps after a few idle seconds and then takes 400 ms or more to
    answer, is awake by the time a search arrives. Called when the search box opens. A model or index freed while
    idle starts loading again here, while the query is still being typed."""
    global _last_wake
    if not semantic_available() or _warming.is_set() or time.monotonic() - _last_wake < 2:
        return
    if _model is None or _ix().loaded is None:
        _last_wake = time.monotonic()
        threading.Thread(target=tenant.bound(warm), name="recall-warm", daemon=True).start()
        return
    _last_wake = time.monotonic()
    threading.Thread(target=lambda: _embed_now([QUERY_PREFIX + "wake"]), name="recall-wake", daemon=True).start()


def embed(texts: list[str]) -> np.ndarray:
    """Unit-length float32 vectors, one row per text. Tests replace this with a cheap stand-in."""
    return _embed_with_model(texts)


def chunk_text(text: str) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        return []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for p in paragraphs:
        while len(p) > CHUNK_CHARS:
            cut = p.rfind(" ", 0, CHUNK_CHARS)
            cut = cut if cut > CHUNK_CHARS // 2 else CHUNK_CHARS
            if current:
                chunks.append(current)
                current = ""
            chunks.append(p[:cut].strip())
            p = p[max(cut - CHUNK_OVERLAP, 1):].strip()
        if len(current) + len(p) + 2 > CHUNK_CHARS and current:
            chunks.append(current)
            current = current[-CHUNK_OVERLAP:].split(" ", 1)[-1] + "\n\n" + p if CHUNK_OVERLAP else p
        else:
            current = f"{current}\n\n{p}" if current else p
    if current:
        chunks.append(current)
    return chunks[:MAX_CHUNKS]


def item_text(row: sqlite3.Row | dict) -> str:
    """What gets embedded: the title and summary give every chunk context, then the body.

    An item with no text and only a camera- or recorder-style name ("IMG_2041", "eff04369") has nothing
    meaningful to embed, and its vector would match unrelated searches, so it gets none."""
    from .titles import GENERIC_NAME

    body = "\n\n".join(t for t in (row["body_text"], row["extracted_text"]) if t)
    title = row["title"] or ""
    if not body.strip() and not row["summary"] and GENERIC_NAME.match(title.rsplit(".", 1)[0].strip()):
        return ""
    return "\n\n".join(t for t in (title, row["summary"], body) if t)


PACK_BATCH = 2000


def pack_old_chunks() -> int:
    """Rewrites chunks stored before packing, a batch per transaction so typing isn't held up. Returns how many.
    The vectors come out exactly as the loaded index already holds them, so it needs no refresh."""
    mlx = importlib.util.find_spec("mlx") is not None
    done = after = 0
    while True:
        with transaction() as c:
            # By rowid, so each batch starts where the last stopped instead of scanning past rows already done.
            batch = c.execute("SELECT rowid, text, vec FROM chunks WHERE rowid > ? ORDER BY rowid LIMIT ?",
                              (after, PACK_BATCH)).fetchall()
            if not batch:
                return done
            after = batch[-1]["rowid"]
            rows = [r for r in batch if isinstance(r["text"], str)]
            if not rows:
                continue
            old = [r for r in rows if mlx and not is_packed(r["vec"])]
            packed = dict(zip((r["rowid"] for r in old),
                              pack(np.vstack([np.frombuffer(r["vec"], np.float16) for r in old])) if old else []))
            c.executemany("UPDATE chunks SET text = ?, vec = ? WHERE rowid = ?",
                          [(pack_text(r["text"]), packed.get(r["rowid"], r["vec"]), r["rowid"]) for r in rows])
        done += len(rows)


def _content_hash(text: str) -> str:
    return hashlib.sha256((get_settings().embed_model + "\0" + text).encode()).hexdigest()


# Text with no real word, like a camera file name (G0131639, eff1a328), has no meaning to match; its vector sits
# close to every short query and pushes real matches down.
REAL_WORD = re.compile(r"(?<![^\W_])[^\W\d_]{3,}(?![^\W_])")


def text_digest(text: str) -> str:
    return _content_hash(text) + ("" if REAL_WORD.search(text) else ":none")


def embed_item(item_id: str) -> None:
    embed_items([item_id])


class _Plan(NamedTuple):
    digest: str
    context: str
    chunks: list[str]
    inputs: list[str]
    # Vectors kept from before, by passage position.
    kept: dict[int, bytes]


def _prepare(item_id: str) -> _Plan | None:
    """What an item needs embedded. None when it's missing or already up to date."""
    with connect() as c:
        row = c.execute(
            "SELECT i.title, i.summary, i.body_text, untext(i.extracted_text) AS extracted_text, e.hash, e.context "
            "FROM items i LEFT JOIN embed_state e ON e.item_id = i.id WHERE i.id = ?", (item_id,)
        ).fetchone()
        if not row:
            return None
        text = item_text(row)
        digest = text_digest(text)
        if row["hash"] == digest:
            return None
        title = row["title"]
        context = f"{get_settings().embed_model}\0{title or ''}"
        chunks = chunk_text(text) if not digest.endswith(":none") else []
        # An edit usually changes a few passages of a long item; the rest keep their vectors, as long as the model
        # and the title that prefixes each passage are the same.
        old = {}
        if chunks and row["context"] == context:
            old = {unpack_text(r["text"]): r["vec"] for r in c.execute(
                "SELECT text, vec FROM chunks WHERE item_id = ?", (item_id,))}
    kept = {i: old[ch] for i, ch in enumerate(chunks) if ch in old}
    # Prefixing each chunk with the title keeps a later chunk findable by what the whole item is about.
    inputs = [f"{title}\n\n{ch}" if title and not ch.startswith(title) else ch for ch in chunks]
    return _Plan(digest, context, chunks, inputs, kept)


def fill_contexts(batch: int = 2000) -> int:
    """Record the model and title for items embedded before they were recorded, where the stored passages are
    still current, so editing them re-embeds only what changed. Returns how many were filled."""
    model = get_settings().embed_model
    done = after = 0
    while True:
        with connect() as c:
            rows = c.execute(
                """SELECT i.rowid, i.id, i.title, i.summary, i.body_text, untext(i.extracted_text) AS extracted_text,
                          e.hash FROM items i JOIN embed_state e ON e.item_id = i.id
                   WHERE i.rowid > ? AND e.context IS NULL ORDER BY i.rowid LIMIT ?""", (after, batch)).fetchall()
        if not rows:
            return done
        after = rows[-1]["rowid"]
        current = [(f"{model}\0{r['title'] or ''}", r["id"]) for r in rows if text_digest(item_text(r)) == r["hash"]]
        with transaction() as c:
            c.executemany("UPDATE embed_state SET context = ? WHERE item_id = ? AND context IS NULL", current)
        done += len(current)


def embed_items(item_ids: list[str]) -> None:
    """Embed several items in one run of the model, which on a large import of short emails is about a quarter
    quicker than one item at a time. Each item is saved in its own transaction."""
    plans = {i: p for i in item_ids if (p := _prepare(i))}
    todo = [(item_id, k) for item_id, p in plans.items() for k in range(len(p.chunks)) if k not in p.kept]
    vectors = dict(zip(todo, pack(embed([plans[i].inputs[k] for i, k in todo])))) if todo else {}
    for item_id, p in plans.items():
        with transaction() as c:
            c.execute("DELETE FROM chunks WHERE item_id = ?", (item_id,))
            c.executemany("INSERT INTO chunks (item_id, idx, text, vec) VALUES (?, ?, ?, ?)",
                          [(item_id, k, pack_text(ch), p.kept.get(k) or vectors[(item_id, k)])
                           for k, ch in enumerate(p.chunks)])
            c.execute(
                """INSERT INTO embed_state (item_id, hash, context) VALUES (?, ?, ?)
                   ON CONFLICT(item_id) DO UPDATE SET hash = excluded.hash, context = excluded.context""",
                (item_id, p.digest, p.context),
            )
        refresh_item(item_id)


def invalidate() -> None:
    ix = _ix()
    with _index_lock:
        ix.loaded = None


def refresh_item(item_id: str) -> None:
    """Mark an item whose vectors or trashed state changed. Call it only once the change is committed (see
    db.after_commit). The next search brings all marked items up to date in one pass, instead of reloading
    every vector, and a bulk import costs one pass rather than one per item."""
    ix = _ix()
    with _index_lock:
        if ix.loaded is not None:
            ix.dirty.add(item_id)


def _apply_dirty(ix: _Index) -> None:
    """Swap the marked items' rows in the loaded index for their committed ones. Caller holds _index_lock."""
    matrix, ids, idxs = ix.loaded
    dirty = set(ix.dirty)
    ix.dirty.clear()
    marks = placeholders(dirty)
    with connect() as c:
        fresh = c.execute(
            f"""SELECT ch.item_id, ch.idx, ch.vec FROM chunks ch JOIN items i ON i.id = ch.item_id
                WHERE ch.item_id IN ({marks}) AND i.trashed_at IS NULL ORDER BY ch.item_id, ch.idx""", list(dirty)).fetchall()
    old = [k for k, i in enumerate(ids) if i in dirty]
    if [(r["item_id"], r["idx"]) for r in fresh] == sorted((ids[k], idxs[k]) for k in old):
        # Same chunks as before, as after most edits: overwrite in place instead of copying the matrix.
        pos = {(ids[k], idxs[k]): k for k in old}
        for r in fresh:
            matrix[pos[(r["item_id"], r["idx"])]] = vector(r["vec"])
        return
    new = np.vstack([vector(r["vec"]) for r in fresh]) if fresh else None
    if new is not None and len(ids) and matrix.shape[1] != new.shape[1]:
        ix.loaded = None  # A different model's vectors: reload the lot.
        return
    keep = np.ones(len(ids), dtype=bool)
    keep[old] = False
    kept = np.flatnonzero(keep)
    ids, idxs = [ids[k] for k in kept] + [r["item_id"] for r in fresh], [idxs[k] for k in kept] + [r["idx"] for r in fresh]
    if isinstance(matrix, Quantized):
        ix.loaded = (matrix.kept(kept, new), ids, idxs) if ids else (np.zeros((0, matrix.shape[1]), np.float32), ids, idxs)
        return
    _set(ix, matrix[keep] if new is None else np.vstack([matrix[keep].reshape(-1, new.shape[1]), new]), ids, idxs)


def _set(ix: _Index, matrix: np.ndarray, ids: list[str], idxs: list[int]) -> None:
    """Hold the vectors for searching: quantized in GPU memory with MLX (Apple silicon), float32 elsewhere, as
    NumPy's float16 products are ten times slower."""
    if len(matrix) and importlib.util.find_spec("mlx") is not None:
        try:
            ix.loaded = (Quantized.of(matrix), ids, idxs)
            return
        except Exception:
            log.warning("couldn't hold the search vectors with MLX", exc_info=True)
    ix.loaded = (matrix.astype(np.float32, copy=False), ids, idxs)


def _load_index() -> tuple["np.ndarray | Quantized", list[str], list[int]]:
    ix = _ix()
    with _index_lock:
        if ix.loaded is not None and ix.dirty:
            _apply_dirty(ix)
        if ix.loaded is None:
            ix.dirty.clear()
            with connect() as c:
                c.execute("BEGIN")  # The count and the rows from the same moment.
                live = "FROM chunks ch JOIN items i ON i.id = ch.item_id WHERE i.trashed_at IS NULL"
                n = c.execute(f"SELECT count(*) {live}").fetchone()[0]
                ids, idxs, loaded = read_all(c.execute(f"SELECT ch.item_id, ch.idx, ch.vec {live} ORDER BY ch.rowid"), n)
                c.execute("COMMIT")
            ix.loaded = (loaded, ids, idxs)
        _used(ix)
        idle.used("search index", _free_indexes, _index_lock)
        return ix.loaded


_query_cache: dict[str, np.ndarray] = {}
QUERY_CACHE_SIZE = 256


def query_vector(query: str) -> np.ndarray:
    """The query's vector, cached: typing, deleting and retyping repeats queries, and embedding is most of the cost."""
    vec = _query_cache.get(query)
    if vec is None:
        vec = _embed_now([QUERY_PREFIX + query])[0].astype(np.float32)
        if len(_query_cache) >= QUERY_CACHE_SIZE:
            _query_cache.pop(next(iter(_query_cache)))
        _query_cache[query] = vec
    return vec


def chunks(pairs: list[tuple[str, int]]) -> dict[tuple[str, int], str]:
    """The text of several chunks at once, keyed by (item_id, idx)."""
    if not pairs:
        return {}
    with connect() as c:
        rows = c.execute(
            "SELECT item_id, idx, text FROM chunks WHERE (item_id, idx) IN (VALUES "
            + ",".join("(?, ?)" for _ in pairs) + ")",
            [v for p in pairs for v in p],
        ).fetchall()
    return {(r["item_id"], r["idx"]): unpack_text(r["text"]) for r in rows}


# A book's best passage is the best of a thousand tries, so it scores a little high against any query. Each
# tenfold in passages costs this much, which puts a note that is about the subject back above a book that
# mentions it once.
LONG_PENALTY = 0.02
_penalty: tuple[list[str], np.ndarray] | None = None


def _length_penalty(item_ids: list[str]) -> np.ndarray:
    global _penalty
    cached = _penalty
    if cached is None or cached[0] is not item_ids or len(cached[1]) != len(item_ids):
        _, inverse, counts = np.unique(np.array(item_ids), return_inverse=True, return_counts=True)
        cached = _penalty = (item_ids, np.log10(counts[inverse]).astype(np.float32))
    return LONG_PENALTY * cached[1]


def search(query: str, limit: int = 50, trim: bool = True) -> list[tuple[str, float, int]]:
    """Best-matching items as (item_id, score, best chunk index), highest score first. With `trim` False the weak
    ones are kept, for a caller that filters first and then calls trim_weak itself."""
    # Searches in the first seconds after startup get keyword results now rather than waiting for the model.
    if not query.strip() or _warming.is_set():
        return []
    matrix, item_ids, idxs = _load_index()
    if not item_ids:
        return []
    found = scores(matrix, query_vector(query.strip())) - _length_penalty(item_ids)
    # Deep enough that one book's many passages can't crowd other items out of the running.
    depth = min(max(limit * 8, 2000), len(found))
    # Only the best few hundred chunks can matter, so they are picked out without sorting all of them.
    top = np.argpartition(-found, depth - 1)[:depth]
    best: dict[str, tuple[float, int]] = {}
    for pos in top[np.argsort(-found[top])]:
        item_id = item_ids[pos]
        if item_id not in best:
            best[item_id] = (float(found[pos]), idxs[pos])
            if len(best) >= limit:
                break
    hits = [(i, s, idx) for i, (s, idx) in best.items()]
    return trim_weak(hits) if trim else hits


def trim_weak(hits: list[tuple[str, float, int]]) -> list[tuple[str, float, int]]:
    """Drop weak matches from hits sorted best first."""
    settings = get_settings()
    top = hits[0][1] if hits else 0.0
    # Scores bunch together for short queries, so a match must also stand near the best one, not just pass a floor.
    cutoff = max(settings.semantic_min_score, top - settings.semantic_margin)
    kept = [h for h in hits if h[1] >= cutoff]
    for k in range(1, len(kept) - 2):
        if kept[k - 1][1] - kept[k][1] >= settings.semantic_gap:
            return kept[:k]
    return kept


def chunk(item_id: str, idx: int) -> str:
    with connect() as c:
        row = c.execute("SELECT text FROM chunks WHERE item_id = ? AND idx = ?", (item_id, idx)).fetchone()
    return unpack_text(row["text"]) if row else ""


def related(item_id: str, limit: int = 5) -> list[tuple[str, float]]:
    """Items closest in meaning to this one, by the average of its chunk vectors."""
    matrix, item_ids, _ = _load_index()
    own = [i for i, x in enumerate(item_ids) if x == item_id]
    if not own:
        return []
    centroid = matrix[own].astype(np.float32, copy=False).mean(axis=0)
    norm = np.linalg.norm(centroid)
    if not norm:
        return []
    found = scores(matrix, centroid / norm)
    best: dict[str, float] = {}
    for pos in np.argsort(-found):
        other = item_ids[pos]
        if other == item_id or other in best:
            continue
        best[other] = float(found[pos])
        if len(best) >= limit:
            break
    return [(i, s) for i, s in best.items() if s >= get_settings().semantic_min_score]


def neighbours(item_id: str, candidates: set[str], limit: int = 15) -> list[tuple[str, float]]:
    """The candidate items closest in meaning to this one: each scored by its best chunk against this item's
    average vector."""
    return neighbours_many([item_id], candidates, limit).get(item_id, [])


def neighbours_many(item_ids: list[str], candidates: set[str], limit: int = 15) -> dict[str, list[tuple[str, float]]]:
    """neighbours() for many items at once: one pass over the index and one matrix product per batch, which
    keeps the Organise page quick on a large library."""
    matrix, ids, _ = _load_index()
    cents = centroids(item_ids)
    if not cents or not candidates:
        return {}
    # Candidate chunks grouped by item, so each item's best chunk is a max over a contiguous run.
    pairs = sorted((x, pos) for pos, x in enumerate(ids) if x in candidates)
    if not pairs:
        return {}
    cand_items: list[str] = []
    starts: list[int] = []
    for n, (x, _) in enumerate(pairs):
        if not cand_items or cand_items[-1] != x:
            cand_items.append(x)
            starts.append(n)
    rows = np.array([pos for _, pos in pairs])
    # Kept quantized: unpacking them would allocate several times the memory on each call.
    chunks = matrix.kept(rows, None) if isinstance(matrix, Quantized) else matrix[rows].astype(np.float32, copy=False)
    index_of = {x: n for n, x in enumerate(cand_items)}
    wanted = [i for i in item_ids if i in cents]
    out: dict[str, list[tuple[str, float]]] = {}
    for b in range(0, len(wanted), 64):
        batch = wanted[b:b + 64]
        best = np.maximum.reduceat(scores(chunks, np.vstack([cents[i] for i in batch]).T), starts, axis=0)
        for col, item_id in enumerate(batch):
            got = best[:, col]
            if item_id in index_of:
                got[index_of[item_id]] = -np.inf
            k = min(limit, len(got))
            top = np.argpartition(-got, k - 1)[:k]
            out[item_id] = [(cand_items[t], float(got[t])) for t in top[np.argsort(-got[top])] if np.isfinite(got[t])]
    return out


def centroids(item_ids: list[str]) -> dict[str, np.ndarray]:
    """Each item's average chunk vector, normalised. Items without embeddings are left out."""
    matrix, ids, _ = _load_index()
    wanted = set(item_ids)
    rows: dict[str, list[int]] = {}
    for pos, i in enumerate(ids):
        if i in wanted:
            rows.setdefault(i, []).append(pos)
    if not rows:
        return {}
    # One read for all the rows: each read of the quantized index has a fixed cost.
    order = list(rows)
    sizes = [len(rows[i]) for i in order]
    sums = np.add.reduceat(matrix[[p for i in order for p in rows[i]]], np.cumsum([0, *sizes[:-1]]), axis=0)
    out = {}
    for i, total in zip(order, sums):
        n = np.linalg.norm(total)
        if n:
            out[i] = total / n
    return out


# Short texts (a title and a line) match each other too easily to call them duplicates.
MIN_DUPLICATE_TEXT = 200


def similar_pairs(threshold: float) -> list[tuple[str, str, float]]:
    """Pairs of items whose first chunks are nearly identical: likely the same document saved twice."""
    with connect() as c:
        rows = c.execute(
            "SELECT ch.item_id, ch.vec, ch.text FROM chunks ch JOIN items i ON i.id = ch.item_id "
            "WHERE ch.idx = 0 AND i.trashed_at IS NULL AND i.source NOT IN ('drive', 'gmail')",
        ).fetchall()
    rows = [r for r in rows if len(unpack_text(r["text"])) >= MIN_DUPLICATE_TEXT]
    if len(rows) < 2:
        return []
    ids = [r["item_id"] for r in rows]
    m = np.vstack([vector(r["vec"]) for r in rows])
    pairs = []
    for start in range(0, len(ids), 512):
        block = m[start:start + 512] @ m.T
        for bi, row in enumerate(block):
            i = start + bi
            for j in np.nonzero(row >= threshold)[0]:
                if j > i:
                    pairs.append((ids[i], ids[j], float(row[j])))
    return pairs
