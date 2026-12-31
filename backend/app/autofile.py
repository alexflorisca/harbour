"""Organising without AI: an item belongs in the notebook its closest filed neighbours share.

Suggestions are shown on any item. New items are filed automatically only when the match is close; items saved
before this existed are left alone, so nothing already in place moves.
"""

import math
import re
from collections import Counter, defaultdict

from . import ai, embeddings, items, listing
from .db import connect, kv_get, kv_set, transaction

SUGGEST_AT = 0.6
FILE_AT = 0.75
MIN_SHARE = 0.6
MIN_TEXT = 200
NEIGHBOURS = 10


def _filed() -> tuple[dict[str, str], dict[str, str]]:
    """The notebook of every item that is in one, and the notebooks' names."""
    with connect() as c:
        notebook = {
            r["id"]: r["notebook_id"]
            for r in c.execute(
                "SELECT id, notebook_id FROM items INDEXED BY items_own WHERE trashed_at IS NULL AND source NOT IN ('drive', 'gmail') AND notebook_id IS NOT NULL"
            )
        }
        names = {r["id"]: r["name"] for r in c.execute("SELECT id, name FROM notebooks")}
    return notebook, names


def suggest(item_id: str) -> dict:
    """The notebook this item probably belongs in: {"notebook": {id, name, score, sure} | None}."""
    if not embeddings.semantic_available() or items.get_item(item_id)["notebook_id"]:
        return {"notebook": None}
    filed = _filed()
    return _judge(embeddings.neighbours(item_id, set(filed[0]), NEIGHBOURS), filed)


def _judge(near: list[tuple[str, float]], filed: tuple[dict[str, str], dict[str, str]]) -> dict:
    """The notebook an item's nearest filed neighbours share, if enough of them share one."""
    notebook, names = filed
    votes: dict[str, float] = defaultdict(float)
    top: dict[str, float] = {}
    for o, s in near:
        if s >= SUGGEST_AT and o in notebook:
            votes[notebook[o]] += s
            top.setdefault(notebook[o], s)
    if votes:
        best = max(votes, key=votes.__getitem__)
        if votes[best] / sum(votes.values()) >= MIN_SHARE and best in names:
            return {"notebook": {"id": best, "name": names[best], "score": round(top[best], 3), "sure": top[best] >= FILE_AT}}
    return {"notebook": None}


def _suggest_all(ids: list[str]) -> dict[str, dict]:
    """suggest() for unfiled items, with their neighbours found in one batch."""
    filed = _filed()
    near = embeddings.neighbours_many(ids, set(filed[0]), NEIGHBOURS)
    return {i: _judge(near.get(i, []), filed) for i in ids}


def _unfiled_ids(limit: int) -> list[str]:
    """The newest unfiled notes and files, not counting emails and Drive files."""
    # Without fresh planner statistics SQLite picks items_notebook instead, which walks every unfiled email:
    # seconds rather than a millisecond.
    with connect() as c:
        return [r["id"] for r in c.execute(
            "SELECT id FROM items INDEXED BY items_unfiled "
            "WHERE notebook_id IS NULL AND trashed_at IS NULL AND source NOT IN ('drive', 'gmail') "
            "ORDER BY created_at DESC LIMIT ?", (limit,),
        )]


def unfiled(limit: int = 200) -> list[dict]:
    """Items not in a notebook that have a suggestion, newest first."""
    if not embeddings.semantic_available():
        return []
    ids = _unfiled_ids(limit)
    found = {i: s for i, s in _suggest_all(ids).items() if s["notebook"]}
    rows = {r["id"]: r for r in listing.list_by_ids(list(found))}
    return [{"item": rows[i], **found[i]} for i in ids if i in found and i in rows]


GROUP_AT = 0.8
MIN_GROUP = 3


def _name(titles: list[str], c) -> str | None:
    """A notebook name from the word, or pair of adjacent words, that most titles share and the rest of the library
    rarely uses."""
    from .search.fts import STOPWORDS

    total = c.execute("SELECT COUNT(*) FROM items WHERE trashed_at IS NULL").fetchone()[0] or 1
    idf_cache: dict[str, float] = {}

    def idf(word: str) -> float:
        if word not in idf_cache:
            row = c.execute("SELECT n FROM vocab WHERE word = ?", (word,)).fetchone()
            idf_cache[word] = math.log(total / (1 + (row["n"] if row else 0))) + 1
        return idf_cache[word]

    spellings: dict[str, Counter] = defaultdict(Counter)
    coverage: Counter = Counter()
    for t in titles:
        tokens = re.findall(r"\w[\w'&-]*", t)
        # Only real words of three letters or more; numbers and dates break up phrases instead.
        words = [w if re.fullmatch(r"[^\W\d_][\w'&-]{2,}", w) else None for w in tokens]
        for w in filter(None, words):
            spellings[w.lower()][w] += 1
        lower = [w.lower() if w and w.lower() not in STOPWORDS else None for w in words]
        grams = {(w,) for w in lower if w}
        grams |= {(a, b) for a, b in zip(lower, lower[1:]) if a and b}
        coverage.update(grams)
    scored = [
        # A phrase is worth a little more than its rarer word alone, so "Council Tax" beats "Council".
        (n / len(titles) * max(idf(w) for w in gram) * (1.15 if len(gram) == 2 else 1), gram)
        for gram, n in coverage.items() if n >= len(titles) / 2
    ]
    if not scored:
        return None
    best = max(scored)[1]

    def spell(word: str) -> str:
        common = spellings[word].most_common(1)[0][0]
        return common.capitalize() if common.islower() else common

    return " ".join(spell(w) for w in best)


def new_notebooks(limit: int = 300) -> list[dict]:
    """Groups of unfiled items that belong together but fit no existing notebook, each with a suggested name."""
    import numpy as np
    from scipy.cluster.hierarchy import fcluster, linkage

    if not embeddings.semantic_available():
        return []
    ids = _unfiled_ids(limit)
    # Items that clearly belong in a notebook already are left to the per-item suggestions.
    suggestions = _suggest_all(ids)
    ids = [i for i in ids if not (suggestions[i]["notebook"] and suggestions[i]["notebook"]["sure"])]
    vectors = embeddings.centroids(ids)
    ids = [i for i in ids if i in vectors]
    if len(ids) < MIN_GROUP:
        return []
    labels = fcluster(linkage(np.vstack([vectors[i] for i in ids]), method="average", metric="cosine"),
                      t=1 - GROUP_AT, criterion="distance")
    members: dict[int, list[str]] = defaultdict(list)
    for item_id, label in zip(ids, labels):
        members[label].append(item_id)
    groups = []
    with connect() as c:
        for group in sorted(members.values(), key=len, reverse=True):
            if len(group) < MIN_GROUP:
                continue
            rows = listing.list_by_ids(group)
            name = _name([r["title"] for r in rows if r["title"]], c)
            if name:
                groups.append({"name": name, "items": rows})
    return groups


def start_point() -> int:
    """Items added after this rowid are new enough to file automatically. Fixed the first time it is asked."""
    mark = kv_get("autofile_after_rowid")
    if mark is None:
        with connect() as c:
            mark = str(c.execute("SELECT COALESCE(MAX(rowid), 0) FROM items").fetchone()[0])
        kv_set("autofile_after_rowid", mark)
    return int(mark)


def apply(item_id: str) -> bool:
    """File a new item where its neighbours are, once it has enough text. Runs once per item, and never when AI
    organising is on, because that does the same job better. Returns whether anything changed."""
    if ai.available():
        return False
    after = start_point()
    with connect() as c:
        row = c.execute(
            "SELECT rowid, organised, source, body_text, untext(extracted_text) AS extracted_text FROM items WHERE id = ? AND trashed_at IS NULL",
            (item_id,),
        ).fetchone()
    if not row or row["organised"] or row["source"] in ("drive", "gmail") or row["rowid"] <= after:
        return False
    if len((row["body_text"] or "") + (row["extracted_text"] or "")) < MIN_TEXT:
        return False
    s = suggest(item_id)
    notebook = s["notebook"]["id"] if s["notebook"] and s["notebook"]["sure"] else None
    with transaction() as c:
        # Mark it either way: if the user moves it later, a re-embed must not move it back.
        c.execute("UPDATE items SET organised = 1 WHERE id = ?", (item_id,))
        if notebook:
            c.execute("UPDATE items SET notebook_id = ? WHERE id = ? AND notebook_id IS NULL", (notebook, item_id))
            items.reindex(c, item_id)
    return bool(notebook)
