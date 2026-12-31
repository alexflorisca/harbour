"""Spelling correction for searches, against the user's own vocabulary."""

import re
import sqlite3

from rapidfuzz import process
from rapidfuzz.distance import DamerauLevenshtein

from ..db import connect
from .fts import fts_query
from .query import parse
from .vocabulary import prefix_count, vocabulary

WORD_RE = re.compile(r"[^\W\d_]{3,24}")


def corrections(term: str, limit: int = 5, force: bool = False) -> list[str]:
    """Likely intended words for a term that matches nothing, or only a word or two of OCR noise ("postre" begins
    "postrema" once, but meant "posture"), most likely first. The caller keeps the term itself as an alternative.

    With `force`, for a search that found nothing, a real but rare word is corrected too: "brad" for "brand"."""
    term = term.lower()
    # Accents are folded by the index, so an accented word is not a typo for an unaccented one.
    if len(term) < 3 or not WORD_RE.fullmatch(term) or not term.isascii():
        return []
    if not force and _indexed(term):
        return []
    words, freq = vocabulary().refresh_if_grown()
    if not words:
        return []
    # How often the term itself already appears: as a whole word when forced, else as the start of any word.
    seen = freq.get(term, 0) if force else prefix_count(term, words, freq)
    if seen > (2 if force else 1) or (freq.get(term, 0) and not force):
        return []
    max_edits = 1 if len(term) <= 5 else 2
    found = process.extract(
        term, words, scorer=DamerauLevenshtein.distance, score_cutoff=max_edits, limit=50,
    )
    if seen:
        found = [f for f in found if f[0] != term and not f[0].startswith(term) and freq.get(f[0], 0) >= max(5, 5 * seen)]
    if len(term) == 3:
        # Three letters are one edit from dozens of words; only a common four-letter word with the same first
        # letter, a missing vowel as in "rnt", is a safe guess.
        found = [f for f in found if len(f[0]) == 4 and f[0][0] == term[0] and freq.get(f[0], 0) >= 5]
    if not found:
        return []
    # Fewer edits first, then the word the user has written most; a shared first letter breaks ties. Words needing
    # more edits than the best are dropped: "councl" means "council", and "crunch" would only add noise.
    ranked = sorted(found, key=lambda f: (f[1], f[0][0] != term[0], -freq.get(f[0], 0)))
    return [w for w, d, _i in ranked[:limit] if d == ranked[0][1]]


def _indexed(term: str) -> bool:
    """True when the index matches the word through stemming though the vocabulary lacks it: "salary" when the
    library only has "salaries"."""
    with connect() as c:
        return c.execute("SELECT 1 FROM items_fts WHERE items_fts MATCH ? LIMIT 1", (f'"{term}"',)).fetchone() is not None


def correct_terms(text: str, force: bool = False) -> dict[str, list[str]]:
    out = {}
    for term in re.findall(r'"[^"]+"|\S+', text):
        if term.startswith('"') or term.startswith("-"):
            continue
        cleaned = re.sub(r"[^\w]", "", term).lower()
        fixes = corrections(cleaned, force=force)
        if fixes:
            out[cleaned] = fixes
    return out


def corrected(q: str, any_terms: bool) -> tuple[dict[str, list[str]], str | None]:
    """Spelling corrections for a search and the keyword match that uses them. A search that finds nothing as
    typed is corrected harder."""
    fixes = correct_terms(q)
    match = fts_query(q, fixes, any_terms=any_terms)
    # Whole words matching means the prefixes do too, and is far quicker to check for common words.
    whole = fts_query(q, fixes, prefix=False, any_terms=any_terms)
    if match and not (whole and _any_match(whole)) and not _any_match(match):
        fixes = correct_terms(q, force=True) or fixes
        match = fts_query(q, fixes, any_terms=any_terms)
    if fixes and match:
        fixes = _matching_first(q, fixes, any_terms)
    return fixes, match


def _matching_first(q: str, fixes: dict[str, list[str]], any_terms: bool) -> dict[str, list[str]]:
    """Put first, for each corrected word, the correction found alongside the other words, so "grad raios" is
    shown as "grad ratios" when that's what the library has, though "radios" is the commoner word."""
    out = dict(fixes)
    for term, options in fixes.items():
        if len(options) < 2:
            continue
        for option in options:
            if _any_match(fts_query(q, {**out, term: [option]}, any_terms=any_terms) or ""):
                out[term] = [option] + [o for o in options if o != option]
                break
    return out


def _any_match(match: str) -> bool:
    with connect() as c:
        try:
            return c.execute("SELECT 1 FROM items_fts WHERE items_fts MATCH ? LIMIT 1", (match,)).fetchone() is not None
        except sqlite3.OperationalError:
            return False


def corrected_text(q: str, fixes: dict[str, list[str]]) -> str:
    """The query as the user probably meant it, for a "Showing results for …" line."""
    return " ".join(fixes.get(re.sub(r"[^\w]", "", t).lower(), [t])[0] for t in q.split())


def quoted(q: str, fixes: dict[str, list[str]]) -> str:
    """The query with each corrected word quoted, which searches for exactly what was typed."""
    for word in fixes:
        q = re.sub(rf'(?<![\w"]){re.escape(word)}(?![\w"])', lambda m: f'"{m.group(0)}"', q, flags=re.IGNORECASE)
    return q


def meant(q: str) -> str:
    """The words of a search as ranking sees them: filters taken out and spelling corrected."""
    parsed = parse(q)
    text = parsed.text or ""
    fixes = corrected(text, parsed.any_terms)[0] if text else {}
    return corrected_text(text, fixes) if fixes else text
