"""How items connect: what was written on it before, and what mentions it."""

import logging
import re

from . import entities, items, listing
from .db import connect, placeholders
from .search.fts import STOPWORDS

log = logging.getLogger(__name__)

# A note's title is looked for in other items only when it is short enough to be a name people write out.
MAX_TITLE_WORDS = 5


def _semantic():
    from . import embeddings

    return embeddings if embeddings.semantic_available() else None


WRITTEN_BEFORE_LIMIT = 5
# How far down the meaning matches to look for items worth checking more closely.
CANDIDATES = 30
# The title says what a note is about more surely than its text, so it carries more of the score.
TITLE_WEIGHT = 0.6
# Measured on a real library: below these, the matches were mostly other things that only sound alike.
MIN_SCORE = 0.75
# A match that shares no word in its title must be close in both title and text.
MIN_TITLE_ALONE = 0.88
MIN_TEXT_ALONE = 0.75
# Words in titles too common to show two items are about the same thing.
TITLE_NOISE = STOPWORDS | {"re", "fw", "fwd", "new", "best", "update", "updates", "note", "notes", "letter", "your"}


def _title_words(title: str) -> set[str]:
    words = {w.lower() for w in re.findall(r"[^\W\d_]{3,}", title or "")}
    return {w[:-1] if w.endswith("s") and len(w) > 3 else w for w in words} - TITLE_NOISE


def written_before(item_id: str) -> list[dict]:
    """Earlier items about the same thing as this one. Judged mostly by title, and strict: a wrong suggestion is
    worse than none, so a note on a subject the library hasn't seen gets nothing."""
    emb = _semantic()
    item = items.get_item(item_id)
    title = (item.get("title") or "").strip()
    if not emb or not title:
        return []
    body = " ".join(t for t in (item.get("body_text"), item.get("extracted_text")) if t)
    text = (title + "\n\n" + " ".join(body.split()))[:2000]

    import numpy as np

    matrix, ids, _ = emb._load_index()
    if not ids:
        return []
    scores = emb.scores(matrix, emb.embed([text])[0])
    depth = min(CANDIDATES * 40, len(scores))
    top = np.argpartition(-scores, depth - 1)[:depth]
    content: dict[str, float] = {}
    for pos in top[np.argsort(-scores[top])]:
        other = ids[pos]
        if other != item_id and other not in content:
            content[other] = float(scores[pos])
            if len(content) >= CANDIDATES:
                break
    rows = {r["id"]: r for r in listing.list_by_ids(list(content))}
    candidates = [i for i in content if i in rows and rows[i]["title"]]
    if not candidates:
        return []
    vectors = emb.embed([title] + [rows[i]["title"] for i in candidates])
    title_scores = vectors[1:] @ vectors[0]
    own_words = _title_words(title)
    with connect() as c:
        linked = {r["dst"] for r in c.execute("SELECT dst FROM links WHERE src = ?", (item_id,))}

    picked: list[tuple[float, str]] = []
    for n, other in enumerate(candidates):
        by_title, by_text = float(title_scores[n]), content[other]
        score = TITLE_WEIGHT * by_title + (1 - TITLE_WEIGHT) * by_text
        shares_word = bool(own_words & _title_words(rows[other]["title"]))
        if other in linked or score < MIN_SCORE:
            continue
        if shares_word or (by_title >= MIN_TITLE_ALONE and by_text >= MIN_TEXT_ALONE):
            picked.append((score, other))
    picked.sort(reverse=True)
    out, seen = [], set()
    # Repeats of one email or file under the same title would fill the list with one thing.
    for score, other in picked:
        key = rows[other]["title"].strip().lower()
        if key not in seen:
            seen.add(key)
            out.append({**rows[other], "score": round(score, 3)})
        if len(out) >= WRITTEN_BEFORE_LIMIT:
            break
    return out


# Titles the app gives new items: they name nothing, and match every "new recipe" in a newsletter.
PLACEHOLDER_TITLES = {"new recipe", "new note", "untitled", "untitled note"}


def mentioned_in(item_id: str, title: str, title_is_auto: bool = False) -> list[dict]:
    """Items whose text has this item's title in it but don't link to it: connections nobody had to make. An
    automatic title describes the item rather than naming it, so it isn't looked for."""
    words = re.findall(r"[\w'\-]+", title or "")
    if (title_is_auto or not words or len(words) > MAX_TITLE_WORDS or len(entities.key_for(title)) < 4
            or title.strip().lower() in PLACEHOLDER_TITLES):
        return []
    with connect() as c:
        linked = {r["src"] for r in c.execute("SELECT src FROM links WHERE dst = ?", (item_id,))}
        found = entities.mentions(title, linked | {item_id}, limit=24)
        texts = {r["id"]: " ".join((r["title"], r["body_text"], r["extracted_text"])) for r in c.execute(
            f"SELECT id, title, body_text, untext(extracted_text) AS extracted_text FROM items WHERE id IN ({placeholders(found)})", found)}
    # The keyword index matches word stems ("news" for "new"), so check the title is there as written.
    exact = re.compile(r"(?<!\w)" + r"\W+".join(re.escape(w) + ("s?" if n == len(words) - 1 else "")
                                                for n, w in enumerate(words)) + r"(?!\w)", re.I)
    return listing.list_by_ids([i for i in found if exact.search(texts.get(i, ""))][:8])


def for_item(item_id: str) -> dict:
    item = items.get_item(item_id)
    return {
        "mentioned_in": mentioned_in(item_id, item["title"], item.get("title_is_auto", False)),
    }
