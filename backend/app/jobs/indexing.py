"""Jobs that keep search up to date: the meaning index, the keyword index and the spelling vocabulary."""

import logging

from .. import autofile, embeddings, items, record_index
from ..db import connect, kv_get, kv_set, pack_old_texts, transaction
from ..search.vocabulary import rebuild_vocab
from . import queue
from .registry import handler, once_per_version

log = logging.getLogger(__name__)


# Background embedding (email, Drive, imports) takes this many items to a run of the model. Something just saved
# is embedded on its own, so it isn't kept waiting for the others.
EMBED_GROUP = 16


@handler("embed")
def embed_item(item_id: str, payload: dict) -> None:
    if not embeddings.semantic_available():
        return
    with connect() as c:
        mine = c.execute("SELECT priority FROM jobs WHERE type = 'embed' AND item_id = ? AND status = 'running'",
                         (item_id,)).fetchone()
    more = queue.claim_more("embed", EMBED_GROUP - 1) if mine and mine["priority"] < 0 else []
    try:
        embeddings.embed_items([item_id, *(i for _, i in more)])
        together = True
    except Exception:
        if not more:
            raise
        log.warning("embedding %d items together failed; trying each alone", len(more) + 1, exc_info=True)
        together = False
    # Each claimed job is finished here, with its own error if it has one, so a bad item fails only itself.
    for job_id, other in more:
        try:
            if not together:
                embeddings.embed_items([other])
            autofile.apply(other)
        except items.NotFound:
            queue.finish(job_id, None, other, "embed")
        except Exception as e:
            log.exception("job %s (embed) failed", job_id)
            queue.finish(job_id, f"{type(e).__name__}: {e}"[:1000], other, "embed", queue.transient(e))
        else:
            queue.finish(job_id, None, other, "embed")
        finally:
            queue.done(job_id)
    if not together:
        embeddings.embed_items([item_id])
    autofile.apply(item_id)


@handler("embed_backfill")
def embed_backfill(item_id: str | None, payload: dict) -> None:
    """Queue embeddings for items saved before semantic search was on, or embedded with another model."""
    if not embeddings.semantic_available():
        return
    if kv_get("chunk_cap") != str(embeddings.MAX_CHUNKS):
        # Items cut off at the old limit of 40 passages get the rest of their text embedded, and any over the
        # present limit are cut back to it.
        with transaction() as c:
            c.execute("DELETE FROM embed_state WHERE item_id IN "
                      "(SELECT item_id FROM chunks GROUP BY item_id HAVING count(*) = 40 OR count(*) > ?)",
                      (embeddings.MAX_CHUNKS,))
        kv_set("chunk_cap", str(embeddings.MAX_CHUNKS))
    # Worked out in one read and queued in batches: tens of thousands of emails and Drive files would otherwise
    # take a write transaction each, and hold up the sync writing alongside.
    with connect() as c:
        waiting = {r[0] for r in c.execute("SELECT item_id FROM jobs WHERE type = 'embed' AND status = 'pending'")}
        todo = [
            (r["id"], -2 if r["source"] in ("drive", "gmail") else -1)
            for r in c.execute(
                "SELECT i.id, i.source, i.title, i.summary, i.body_text, untext(i.extracted_text) AS extracted_text, e.hash FROM items i "
                "LEFT JOIN embed_state e ON e.item_id = i.id WHERE i.trashed_at IS NULL"
            )
            if r["id"] not in waiting and r["hash"] != embeddings.text_digest(embeddings.item_text(r))
        ]
    for start in range(0, len(todo), 500):
        with transaction() as c:
            for item_id_, priority in todo[start:start + 500]:
                items.enqueue(c, "embed", item_id_, priority=priority)
    if todo:
        log.info("queued embeddings for %d items", len(todo))


@handler("embed_contexts")
def embed_contexts(item_id: str | None, payload: dict) -> None:
    n = embeddings.fill_contexts()
    kv_set("embed_contexts_filled", "1")
    log.info("noted how %d items were embedded, so edits re-embed only what changed", n)


@handler("pack_chunks")
def pack_chunks(item_id: str | None, payload: dict) -> None:
    n = embeddings.pack_old_chunks()
    kv_set("chunks_packed", "1")
    if n:
        kv_set("vacuum_wanted", "1")
        log.info("packed %d stored chunks; the space is given back at the next start", n)


@handler("pack_texts")
def pack_texts(item_id: str | None, payload: dict) -> None:
    n = pack_old_texts()
    kv_set("texts_packed", "1")
    if n:
        kv_set("vacuum_wanted", "1")
        log.info("compressed the text of %d items; the space is given back at the next start", n)


# Bump when what goes into the keyword index changes, so existing items are rewritten once at startup.
KEYWORD_INDEX_VERSION = "5"


@handler("keyword_reindex")
@once_per_version("keyword_index_version", KEYWORD_INDEX_VERSION)
def keyword_reindex(item_id: str | None, payload: dict) -> None:
    with connect() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM items WHERE trashed_at IS NULL")]
    for start in range(0, len(ids), 200):
        with transaction() as c:
            for i in ids[start:start + 200]:
                items.index_keywords(c, i)
    # Older versions counted a word once per save rather than once per item.
    rebuild_vocab()
    log.info("rebuilt the keyword index for %d items", len(ids))


# Bump when what counts as a vocabulary word changes, so the vocabulary is rebuilt once at startup.
VOCAB_VERSION = "2"


@handler("vocab_backfill")
def vocab_backfill(item_id: str | None, payload: dict) -> None:
    with connect() as c:
        empty = not c.execute("SELECT 1 FROM vocab LIMIT 1").fetchone()
        has_items = c.execute("SELECT 1 FROM items LIMIT 1").fetchone()
    if (empty and has_items) or payload.get("force") or kv_get("vocab_version") != VOCAB_VERSION:
        log.info("built spelling vocabulary from %d items", rebuild_vocab())
    kv_set("vocab_version", VOCAB_VERSION)


@handler("index_records")
def index_records(item_id: str | None, payload: dict) -> None:
    record_index.refresh()
