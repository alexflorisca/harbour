"""The passage of each result that shows why it matched, with the hits marked."""

import re
import sqlite3
import threading

from ..db import placeholders
from ..items import keyword_columns
from ..schema import FTS_FIELDS

# Private-use characters mark search hits in snippets so clients can highlight them without trusting HTML.
HIT_START, HIT_END = "", ""


LONG_TEXT = 100_000
# A passage for a long text is looked for in its opening part, which costs a fifth of reading a whole book and is
# where most matches first appear; FTS cuts the passage for the rest.
PASSAGE_SCAN = 200_000
_ROOT = re.compile(r"(ing|ed|es|s|ly)$", re.IGNORECASE)
_snippet_dbs = threading.local()


def _snippet_db() -> sqlite3.Connection:
    """A small in-memory keyword index of this thread's own, for cutting result snippets. The library's index
    keeps no copy of the text, which snippet() needs, so the page's items are put here and matched again: the same
    tokenizer and query give the same passages."""
    db = getattr(_snippet_dbs, "db", None)
    if db is None:
        db = _snippet_dbs.db = sqlite3.connect(":memory:", isolation_level=None)
        db.execute(f"CREATE VIRTUAL TABLE page USING fts5({FTS_FIELDS})")
    return db


def snippets(c: sqlite3.Connection, item_ids: list[str], match: str) -> dict[str, str]:
    """The best passage of each item for the query, highlighted."""
    snip = lambda col: f"snippet(page, {col}, '{HIT_START}', '{HIT_END}', ' … ', 24)"
    # Only the items whose words match; the + stops SQLite running the whole match once per row.
    matched = [r[0] for r in c.execute(
        f"""SELECT item_id FROM items_fts WHERE items_fts MATCH ?
            AND +rowid IN (SELECT rowid FROM items WHERE id IN ({placeholders(item_ids)}))""", (match, *item_ids))]
    columns = {i: found[1] for i in matched if (found := keyword_columns(c, i))}
    if not columns:
        return {}
    db = _snippet_db()
    out: dict[str, str] = {}
    missed: list[str] = []
    # Rolled back afterwards, which empties the index far quicker than deleting the rows.
    db.execute("BEGIN")
    try:
        # A passage from the text says more than the title, which the list shows anyway; the summary next.
        # A match in the title or tags alone gives no passage, so the row shows the item's own opening words
        # instead of repeating its title or tags, which it shows anyway.
        # snippet() reads the whole column, about a second for a few book-length PDFs, so their passage is cut
        # here instead.
        db.executemany("INSERT INTO page (item_id, title, body, extracted, summary, tags) VALUES (?, ?, ?, ?, ?, ?)",
                       [(i, *cols) for i, cols in columns.items()])
        for r in db.execute(
                f"""SELECT item_id, {snip(2)}, CASE WHEN length(extracted) > {LONG_TEXT} THEN NULL ELSE {snip(3)} END,
                           {snip(4)} FROM page WHERE page MATCH ?""", (match,)):
            found = list(r[1:4])
            long = columns[r[0]][2]
            if long and len(long) > LONG_TEXT and not (found[0] and HIT_START in found[0]):
                found[1] = passage(long[:PASSAGE_SCAN], match)
                if not found[1]:
                    # Matched through stemming or accents, which a plain find misses: let FTS cut it after all.
                    missed.append(r[0])
            out[r[0]] = next((t for t in found if t and HIT_START in t), None)
        if missed:
            for r in db.execute(f"""SELECT item_id, {snip(3)} FROM page WHERE page MATCH ?
                                    AND item_id IN ({placeholders(missed)})""", (match, *missed)):
                if r[1] and HIT_START in r[1]:
                    out[r[0]] = r[1]
    finally:
        db.execute("ROLLBACK")
    return out


def passage(text: str, match: str, width: int = 160) -> str | None:
    """A snippet from a long text: the stretch with the most different query terms, the hits marked as by FTS
    snippet(). Terms come from the FTS query; a starred one matches as a prefix. Hits are found with str.find,
    which is many times faster than a regex over a megabyte of text."""
    terms = re.findall(r'"([^"]+)"(\*?)', match.split(" NOT ")[0])
    if not terms:
        return None
    # The index matches word forms ("plants" finds "planted"), so look for the root as a prefix too.
    terms += [(root, "*") for t, _ in terms if " " not in t and (root := _ROOT.sub("", t)) != t and len(root) >= 4]
    lower = text.lower()
    hits: list[tuple[int, str]] = []
    for term, _star in {(t.lower(), star) for t, star in terms}:
        # A phrase is found by its first word; the window around it shows the rest.
        # Capped, as a short word turns up inside thousands of longer ones.
        word, at, n, tries = term.split()[0], 0, 0, 0
        while n < 300 and tries < 2000 and (at := lower.find(word, at)) >= 0:
            tries += 1
            if at == 0 or not lower[at - 1].isalnum():
                hits.append((at, word))
                n += 1
            at += len(word)
    if not hits:
        return None
    hits.sort()
    best, best_n = hits[0][0], 0
    for i, (at, _w) in enumerate(hits):
        n = len({w for a, w in hits[i:i + 12] if a - at < width})
        if n > best_n:
            best, best_n = at, n
    start = max(0, best - width // 4)
    start = text.rfind(" ", 0, start) + 1 if start else 0
    end = text.find(" ", min(len(text), start + width))
    end = len(text) if end < 0 else end
    alternatives = sorted({r"\W+".join(map(re.escape, t.split())) + (r"\w*" if star else r"\b") for t, star in terms},
                          key=len, reverse=True)
    rx = re.compile(r"(?<!\w)(?:" + "|".join(alternatives) + ")", re.IGNORECASE)
    piece = re.sub(r"\s+", " ", rx.sub(lambda m: f"{HIT_START}{m.group(0)}{HIT_END}", text[start:end]))
    return ("… " if start else "") + piece.strip() + (" …" if end < len(text) else "")


def chunk_snippet(text: str, length: int = 220) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= length else text[:length].rsplit(" ", 1)[0] + " …"
