"""Turning a search into queries for the FTS5 keyword index."""

import re

from .dates import date_words

# Words that carry no meaning of their own in a search typed as a question ("how much is the council tax").
# They are left out of keyword matching when the query has other words; meaning search still sees them.
STOPWORDS = frozenset(
    "a an and are as at be by can could did do does for from had has have how i in is it its me much my many of on "
    "or our should that the their there these this to us was we were what when where which who whom why will with "
    "would you your".split()
)


def content_terms(terms: list[str]) -> list[str]:
    """The terms without stopwords, unless that would leave nothing."""
    kept = [t for t in terms if t.lower().strip("'") not in STOPWORDS]
    return kept or terms


def fts_query(q: str, fixes: dict[str, list[str]] | None = None, prefix: bool = True, any_terms: bool = False) -> str | None:
    """An FTS5 query: every term must match as a prefix (or any one, with any_terms), a misspelt term may match its
    corrections instead, "quoted phrases" match exactly and -term excludes. With prefix=False, terms must match whole
    words. Stopwords are dropped when other words remain."""
    fixes = fixes or {}
    terms = content_terms(re.findall(r'"[^"]+"|\S+', q))
    parts, excluded = [], []
    for term in terms:
        if term.startswith('"') and term.endswith('"') and len(term) > 2:
            parts.append(term)
            continue
        negate = is_exclusion(term)
        cleaned = clean_term(term[1:] if negate else term)
        if not cleaned:
            continue
        if negate:
            excluded.append(f'"{cleaned}"*')
            continue
        # A one-letter or two-digit start expands to thousands of index terms, slowing search by seconds for
        # little gain: "Week 1 Day 1" means 1, not 1 to 1999. The index splits words at apostrophes, so "it's"
        # would match "it" then anything starting with s.
        # A date also matches as month and year, as dates in titles are indexed: 17/12/2022 finds "17.12.22".
        spoken = [f'"{d}"'] if (d := date_words(term)) else []
        last = re.split(r"[\W_]+", cleaned.strip("'-@._"))[-1]
        if (not prefix or len(cleaned) < 2 or (cleaned.isdigit() and len(cleaned) < 3)
                or (len(last) < 2 and not last.isdigit())):
            options = [f'"{cleaned}"'] + [f'"{w}"' for w in fixes.get(cleaned.lower(), [])] + spoken
            parts.append(options[0] if len(options) == 1 else f"({' OR '.join(options)})")
            continue
        options = [f'"{cleaned}"', f'"{cleaned}"*'] + [f'"{w}"*' for w in fixes.get(cleaned.lower(), [])] + spoken
        parts.append(options[0] if len(options) == 1 else f"({' OR '.join(options)})")
    if not parts:
        return None
    query = (" OR " if any_terms else " AND ").join(parts)
    if any_terms and excluded:
        query = f"({query})"
    return f"{query} NOT {' NOT '.join(excluded)}" if excluded else query


def clean_term(term: str) -> str:
    """Other punctuation separates words, as it does in the index: "1,200.00" is 1 200 00, "29/09" is 29 09."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\-'@.]", " ", term)).strip(" -")


def is_exclusion(term: str) -> bool:
    """-word excludes; -60.75 is a negative amount, as on a bank statement."""
    return len(term) > 1 and term[0] == "-" and not term[1].isdigit() and term[1] != "-"


def phrase_query(q: str) -> str | None:
    """The whole query as one FTS5 phrase, for ranking items with the words side by side above ones that merely
    contain them. None for a single word, or when the query already uses quotes or exclusions."""
    if '"' in q or any(is_exclusion(t) for t in q.split()):
        return None
    words = [w for w in (re.sub(r"[^\w'\-]", " ", t).strip(" -") for t in q.split()) if w]
    return f'"{" ".join(words)}"' if len(words) >= 2 else None
