"""What was opened from past searches, which is the best sign of what the same search wants next time."""

import re
import sqlite3
from datetime import UTC, datetime

from ..db import transaction
from .fts import content_terms
from .spelling import meant

OPENS_KEPT = 5000
OPEN_MAX_WORDS = 12
OPEN_HALF_LIFE_DAYS = 180


def search_key(q: str) -> str:
    """A search reduced to its words in a fixed order, so "gas safety" and "Safety gas" are the same search."""
    words = [w for w in re.findall(r"\w+", q.lower()) if len(w) > 1]
    return " ".join(sorted(set(content_terms(words) or words)))


def record_open(q: str, item_id: str) -> None:
    """Remember that this item was opened from the results of this search."""
    key = search_key(meant(q))
    if not key or len(key.split()) > OPEN_MAX_WORDS:
        return
    with transaction() as c:
        if not c.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
            return
        c.execute(
            """INSERT INTO search_opens (query, item_id, n, opened_at) VALUES (?, ?, 1, ?)
               ON CONFLICT(query, item_id) DO UPDATE SET n = n + 1, opened_at = excluded.opened_at""",
            (key, item_id, datetime.now(UTC).isoformat(timespec="milliseconds")))
        c.execute("""DELETE FROM search_opens WHERE opened_at <
                     (SELECT opened_at FROM search_opens ORDER BY opened_at DESC LIMIT 1 OFFSET ?)""", (OPENS_KEPT,))


def learned(c: sqlite3.Connection, q: str) -> tuple[dict[str, float], set[str]]:
    """How strongly past searches point at each item, from 0 to 1: the same search counts in full, one sharing
    most of its words counts in proportion, and all of it fades over months. Also the item last opened from this
    very search, if within the half-life."""
    words = set(search_key(q).split())
    # A pasted paragraph isn't a search anyone repeats.
    if not words or len(words) > OPEN_MAX_WORDS:
        return {}, set()
    marks = " OR ".join("query LIKE ? ESCAPE '\\'" for _ in words)
    like = ["%" + re.sub(r"([%_\\])", r"\\\1", w) + "%" for w in words]
    out: dict[str, float] = {}
    newest: tuple[str, str] | None = None
    today = datetime.now(UTC)
    for r in c.execute(f"SELECT query, item_id, n, opened_at FROM search_opens WHERE {marks}", like):
        theirs = set(r["query"].split())
        overlap = len(words & theirs) / len(words | theirs)
        if overlap < 0.5:
            continue
        try:
            age = max((today - datetime.fromisoformat(r["opened_at"])).days, 0)
        except ValueError:
            age = 0
        weight = overlap * (1 + min(r["n"], 3)) / 4 * 0.5 ** (age / OPEN_HALF_LIFE_DAYS)
        out[r["item_id"]] = max(out.get(r["item_id"], 0.0), weight)
        # Of several results opened from one search, the last is the one that was wanted: the earlier ones
        # were looked at and left.
        if overlap == 1 and age <= OPEN_HALF_LIFE_DAYS and (newest is None or r["opened_at"] > newest[0]):
            newest = (r["opened_at"], r["item_id"])
    if newest:
        for item_id in out:
            if item_id != newest[1]:
                out[item_id] /= 2
    return out, {newest[1]} if newest else set()
