"""Ranking search results: keyword and meaning matches fused, nudged by dates and habits, and the first few reranked."""

import logging
import re
import sqlite3
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .. import embeddings, rerank, tenant
from ..db import connect, placeholders
from ..months import MONTHS
from . import vocabulary
from .dates import month_of
from .filters import ITEM_COLUMNS, ITEM_JOINS, SORTS, Filters
from .fts import content_terms, fts_query, is_exclusion, phrase_query
from .history import learned
from .snippets import HIT_END, HIT_START, chunk_snippet, snippets

log = logging.getLogger(__name__)

RRF_K = 60
# Two first places' worth.
DATE_BONUS = 2 / RRF_K
# How much meaning counts against keywords for a search of four or more words.
DESCRIBED_WEIGHT = 3.0
# Three first places' worth for the item opened from the same search last time: more than any other signal.
LEARNED_BONUS = 3 / RRF_K
LOOSE_WEIGHT = 0.5
FUSION_DEPTH = 100
SORTED_DEPTH = 1000
RERANK_MIN_WORDS = 3
# Six does as well as ten or fifteen on test questions, for less than two thirds of the time.
RERANK_DEPTH = 6
RERANK_K = 5
# The reranker's say against the fused order, for a search that isn't a word-for-word quote.
RERANK_WEIGHT = 2.0
# Email crowds out kept documents only where it is most of the library. Measured on one library at 75% email and
# a copy at 23%: a nudge of 0.002 lifted documents in the first and cost an email search in the second. So none
# until email is a quarter of the library, rising by this much per share above.
KEPT_BONUS_PER_SHARE = 0.004
EMAIL_SHARE_EVERY = 600.0
# Receipts are notes made from emails, dated as those were, and there can be as many.
MAIL = ("gmail", "receipt")
# A shop's name as it signs its emails: "Amazon.co.uk".
WEB_ENDING = re.compile(r"(?:\.[a-z]{2,4}){1,2}$")
# Someone who last wrote as plain "Sam" years ago isn't put above Sam Smith, who writes now.
SENDER_LATELY = timedelta(days=365)
BM25 = "bm25(items_fts, 0, 10.0, 1.0, 1.0, 3.0, 5.0)"

_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="recall-search")
# Each extra keyword ranking runs on its own connection alongside the main one: a query of common words matches
# most of the library, and its rankings take a hundred milliseconds each.
_keyword_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="recall-keyword")


@dataclass
class Wanted:
    """A search in the forms the rankings use. The FTS queries are None where a form doesn't apply."""

    text: str  # as the user meant it, with spelling corrected
    match: str | None  # every word, matched as the start of a word
    exact: str | None  # every word, matched whole
    phrase: str | None  # the words side by side
    loose: str | None  # any of the words
    dated: str | None  # titles dated in a month the search names
    months: tuple[str, ...]  # those months, as created_at begins
    years: tuple[str, ...]  # years the search names, with a month or without
    partial: bool  # the last word is still being typed
    semantic: bool  # whether to match by meaning as well


def understand(q: str, meant: str, match: str | None, fixes: dict[str, list[str]], any_terms: bool, semantic: bool) -> Wanted:
    """The forms of the search `q`. Meaning, phrase and title matching use `meant`, the query as corrected by
    `fixes`; keyword matching keeps the typo too."""
    last = re.findall(r"\w+", meant)[-1:]
    partial = bool(last) and not fixes and vocabulary.unfinished(last[0])
    several = len(content_terms(re.findall(r'"[^"]+"|\S+', q))) > 2
    # "april 2023" in the query ranks items dated that month (by the date in their title) above ones that
    # merely mention April somewhere.
    months = [(month_of(m), y) for m, y in re.findall(r"\b([a-z]{3,9})\s+((?:19|20)\d\d)\b", meant.lower())]
    months = [(m, y) for m, y in months if m]
    return Wanted(
        text=meant,
        match=match,
        exact=None if partial else fts_query(q, fixes, prefix=False, any_terms=any_terms),
        phrase=phrase_query(meant),
        loose=fts_query(q, fixes, any_terms=True) if several and not any_terms else None,
        dated=" OR ".join(f'tags : "{m} {y}"' for m, y in months) or None,
        months=tuple(f"{y}-{MONTHS[m]:02d}" for m, y in months),
        years=tuple(re.findall(r"\b(?:19|20)\d\d\b", meant)),
        partial=partial,
        semantic=semantic and _wants_meaning(meant, partial),
    )


def _wants_meaning(q: str, partial: bool) -> bool:
    # A lone half word like "bri" has no meaning to match on.
    if partial and len(re.findall(r"\w+", q)) == 1:
        return False
    # Ids, amounts and dates have no meaning to match on; an embedding of one only finds other ids.
    return bool(re.search(r"[^\W\d_]{3,}", q))


@dataclass
class _Found:
    """Item ids from each ranking, best first."""

    keyword: list[str]
    whole: list[str]
    together: list[str]
    # When no item has every word of a longer query, as with a question written out in full, those with most of
    # them count at half weight, so one word the library lacks doesn't leave only meaning matches.
    some: list[str]
    # With the index of the passage that matched.
    meaning: dict[str, int]
    # The latest emails with every word (whole, unless one is half typed), and the latest from or about it: those with every word in their subject or
    # sender. Each newest first.
    mail: list[str]
    about: list[str]


def _described(wanted: Wanted) -> bool:
    """Whether a search has words enough to be a description of what is wanted rather than a name to look up.
    Numbers and codes describe nothing: "starling 07 jul 23" is a lookup however many terms it has."""
    return len(content_terms(re.findall(r"[^\W\d_]{3,}", wanted.text))) >= 4


def search(c: sqlite3.Connection, wanted: Wanted, filters: Filters, limit: int, offset: int, sort: str | None = None,
           latest_mail: bool = False) -> list[dict]:
    """A page of results. Merges keyword and meaning matches by reciprocal rank, so an item ranked well by either
    comes near the top.

    Whole-word matches count as a third ranking, so "car" finds car documents before "cards" and "care", and
    matches of the whole query as a phrase as a fourth, so "gas safety" ranks the gas safety certificate above a
    letter that mentions gas and safety apart.

    While the last word is still being typed, titles with a word starting with it count as title matches.

    With `latest_mail`, emails and receipts come newest first among themselves, those from or about what was searched for ahead of
    those that only mention it: hundreds can say "Amazon" equally well, and the one wanted is nearly always recent. Where emails stand among everything else is still by relevance."""
    latest_mail = latest_mail and not sort and not _described(wanted)
    found = _find(c, wanted, filters, max(FUSION_DEPTH, offset + limit), sort, latest_mail)
    scores = _fuse(wanted, found)
    if not scores:
        return []
    on_date = _dated(c, wanted, scores)
    past, chosen = learned(c, wanted.text)
    facts = {r["id"]: dict(r) for r in c.execute(
        f"SELECT id, title, pinned, source, created_at, updated_at FROM items WHERE id IN ({placeholders(scores)})",
        list(scores))}
    _nudge(c, wanted, scores, facts, on_date, past)
    senders = _senders(c, facts) if latest_mail else {}
    if sort:
        _, key, reverse = SORTS[sort]
        ranked = sorted((i for i in scores if i in facts), key=lambda i: key(facts[i]), reverse=reverse)
    else:
        ranked = sorted(scores, key=lambda i: -scores[i])
        if latest_mail:
            ranked = _newest_mail_first(ranked, wanted, found, facts, senders, on_date)
    page = ranked[offset:offset + limit]
    if not page:
        return []
    rows = _rows(c, wanted, found, page)
    words = len(content_terms(re.findall(r"\w+", wanted.text)))
    if words >= RERANK_MIN_WORDS and wanted.semantic and not sort and not offset and not wanted.partial and len(rows) > 2:
        _rerank(wanted.text, rows, on_date, chosen, RERANK_WEIGHT if not found.together else 1.0)
        if latest_mail:
            by_id = {r["id"]: r for r in rows}
            rows = [by_id[i] for i in _newest_mail_first(list(by_id), wanted, found, facts, senders, on_date)]
    return rows


def _senders(c: sqlite3.Connection, facts: dict[str, dict]) -> dict[str, str]:
    mails = [i for i, f in facts.items() if f["source"] == "gmail"]
    return {r[0]: r[1] or "" for r in c.execute(
        f"SELECT item_id, sender FROM gmail_messages WHERE item_id IN ({placeholders(mails)})", mails)} if mails else {}


def _newest_mail_first(ranked: list[str], wanted: Wanted, found: _Found, facts: dict[str, dict], senders: dict[str, str],
                       on_date: set[str]) -> list[str]:
    """The same order, with the emails trading places among themselves. First one asked for by its whole subject, then
    those from a month or a year the search names, those lately from a sender of just that name ("Amazon.co.uk", not
    "Amazon Web Services", for "amazon"), the others from or about it, those that mention it, and those with only longer words
    that start the same ("amazonaws" in a link). Newest first in each. The ones found only by meaning or by some of the
    words come last, as they were ranked."""
    every_word = {*found.keyword, *found.mail, *found.about}
    mentions = {*found.whole, *found.mail}
    title = wanted.text.strip().lower()
    by_subject = len(title.split()) >= RERANK_MIN_WORDS
    words = _name_words(wanted)

    lately = (datetime.now(UTC) - SENDER_LATELY).isoformat()

    def named(i: str) -> bool:
        name = WEB_ENDING.sub("", senders.get(i, "").strip().lower())
        return bool(words) and re.findall(r"\w+", name) == words and (
            bool(wanted.years) or facts[i]["created_at"] >= lately)

    def about(i: str) -> bool:
        have = re.findall(r"\w+", f"{facts[i]['title'] or ''} {senders.get(i, '')}".lower())
        *rest, last = words or [""]
        return bool(words) and all(w in have for w in rest) and (
            last in have or (wanted.partial and any(h.startswith(last) for h in have)))

    # "boiler service invoice 2024" is after one email of that year, so the best match comes first, not the latest.
    one = bool(wanted.years) and len(words) >= RERANK_MIN_WORDS
    place = {i: n for n, i in enumerate(ranked)}

    def order(i: str) -> tuple:
        mail = facts[i]
        return (by_subject and (mail["title"] or "").strip().lower() == title,
                i in on_date or bool(wanted.months and mail["created_at"].startswith(wanted.months)),
                bool(wanted.years and mail["created_at"].startswith(wanted.years)),
                *((-place[i],) if one else
                  (3 if named(i) else 2 if about(i) else int(i in mentions), mail["created_at"])))

    mails = [i for i in ranked if i in facts and facts[i]["source"] in MAIL]
    placed = iter(sorted((i for i in mails if i in every_word), key=order, reverse=True) + [i for i in mails if i not in every_word])
    is_mail = set(mails)
    return [next(placed) if i in is_mail else i for i in ranked]


def _name_words(wanted: Wanted) -> list[str]:
    """The words an email's subject or sender must have for it to be about the search."""
    terms = [w for w in wanted.text.lower().split() if not is_exclusion(w)]
    words = re.findall(r"\w+", " ".join(content_terms(terms)))
    # "amazon april 2019" is about Amazon; the rest says when.
    when = {*wanted.years, *(w for w in words if wanted.months and month_of(w))}
    return [w for w in words if w not in when] or words


def _find(c: sqlite3.Connection, wanted: Wanted, filters: Filters, depth: int, sort: str | None,
          latest_mail: bool = False) -> _Found:
    """Run each ranking. The query is embedded on another thread while the keyword rankings run, since each takes a
    few milliseconds."""
    by_meaning = _pool.submit(tenant.bound(embeddings.search), wanted.text, depth, False) if wanted.semantic else None
    whole = _ranked_apart(wanted.exact, filters, depth) if wanted.exact and wanted.exact != wanted.match else None
    together = _ranked_apart(wanted.phrase, filters, depth) if wanted.phrase else None
    # The most relevant matches of a common word needn't include a single recent email.
    mail, about = ([_latest_apart(wanted.exact or wanted.match, filters, depth, []),
                    _latest_apart(wanted.match, filters, depth, _name_words(wanted))]
                   if latest_mail and wanted.match else (None, None))
    # Sorted by date or title, every keyword match should be in the running, not just the most relevant.
    keyword = _ranked_ids(c, wanted.match, filters, max(SORTED_DEPTH, depth) if sort else depth)
    return _Found(
        keyword=keyword,
        whole=whole.result() if whole else [],
        together=together.result() if together else [],
        some=_ranked_ids(c, wanted.loose, filters, depth) if wanted.loose and not keyword else [],
        meaning=_close_in_meaning(c, by_meaning, filters) if by_meaning else {},
        mail=mail.result() if mail else [],
        about=about.result() if about else [],
    )


def _close_in_meaning(c: sqlite3.Connection, job: Future, filters: Filters) -> dict[str, int]:
    try:
        hits = job.result()
    except Exception:
        log.exception("semantic search failed; using keyword results only")
        return {}
    if not hits:
        return {}
    allowed = {r[0] for r in c.execute(
        f"SELECT i.id FROM items i {ITEM_JOINS} WHERE i.id IN ({placeholders(hits)}) AND {filters.sql}",
        (*[h[0] for h in hits], *filters.params))}
    # Weak matches are judged among the ones that pass the filters, not the whole library.
    return {item_id: idx for item_id, _score, idx in embeddings.trim_weak([h for h in hits if h[0] in allowed])}


def _ranked_ids(c: sqlite3.Connection, match: str | None, filters: Filters, limit: int) -> list[str]:
    """Item ids matching an FTS query, best first. Only ids: columns and snippets are fetched for the page shown."""
    if not match:
        return []
    if filters.none:
        # Trashed items aren't in the index, so with no other filter the index alone can rank: joining tens of
        # thousands of matches to items before sorting takes several times as long as the ranking itself.
        try:
            ids = [r[0] for r in c.execute(
                f"SELECT item_id FROM items_fts WHERE items_fts MATCH ? ORDER BY {BM25} LIMIT ?", (match, limit))]
        except sqlite3.OperationalError:
            return []
        live = {r[0] for r in c.execute(
            f"SELECT id FROM items WHERE id IN ({placeholders(ids)}) AND trashed_at IS NULL", ids)} if ids else set()
        return [i for i in ids if i in live]
    sql = f"""SELECT i.id FROM items_fts f JOIN items i ON i.rowid = f.rowid AND i.id = f.item_id {ITEM_JOINS}
              WHERE items_fts MATCH ? AND {filters.sql}
              ORDER BY {BM25} LIMIT ?"""
    try:
        return [r[0] for r in c.execute(sql, (match, *filters.params, limit))]
    except sqlite3.OperationalError:
        return []


def _latest_mail(c: sqlite3.Connection, match: str, filters: Filters, limit: int, words: list[str]) -> list[str]:
    named = "".join(" AND (i.title LIKE ? OR gm.sender LIKE ?)" for _ in words)
    try:
        return [r[0] for r in c.execute(
            f"""SELECT i.id FROM items_fts f JOIN items i ON i.rowid = f.rowid AND i.id = f.item_id {ITEM_JOINS}
                WHERE items_fts MATCH ? AND i.source IN {MAIL} AND {filters.sql}{named}
                ORDER BY i.created_at DESC LIMIT ?""",
            (match, *filters.params, *(f"%{w}%" for w in words for _ in range(2)), limit))]
    except sqlite3.OperationalError:
        return []


def _latest_apart(match: str, filters: Filters, limit: int, words: list[str]) -> Future[list[str]]:
    """The latest emails that match, with all of `words` in their subject or sender."""
    def run():
        with connect() as c:
            return _latest_mail(c, match, filters, limit, words)
    return _keyword_pool.submit(tenant.bound(run))


def _ranked_apart(match: str | None, filters: Filters, limit: int) -> Future[list[str]]:
    def run():
        with connect() as c:
            return _ranked_ids(c, match, filters, limit)
    return _keyword_pool.submit(tenant.bound(run))


def _fuse(wanted: Wanted, found: _Found) -> dict[str, float]:
    """Each item's score, by reciprocal rank in the rankings that have it."""
    scores: dict[str, float] = {}

    def count(ranked, weight: float = 1.0) -> None:
        for rank, item_id in enumerate(ranked):
            scores[item_id] = scores.get(item_id, 0) + weight / (RRF_K + rank)

    count(found.keyword)
    for ranked in (found.whole, found.together):
        for rank, item_id in enumerate(ranked):
            if item_id in scores:
                scores[item_id] += 1 / (RRF_K + rank)
    count(found.some, LOOSE_WEIGHT)
    for item_id in (*found.about, *found.mail):
        scores.setdefault(item_id, 1 / (RRF_K + len(found.keyword)))
    # A query of several words is more a description than a lookup: a long document has every word of it
    # somewhere, so meaning counts more than keywords there.
    # Unless some item has the query word for word: then it is a quote, and keywords are the better judge.
    described = _described(wanted) and not found.together
    count(found.meaning, DESCRIBED_WEIGHT if described else 1)
    return scores


def _dated(c: sqlite3.Connection, wanted: Wanted, scores: dict[str, float]) -> set[str]:
    """The items dated in a month the search names."""
    if not wanted.dated:
        return set()
    return {r[0] for r in c.execute(
        f"""SELECT item_id FROM items_fts WHERE items_fts MATCH ?
            AND +rowid IN (SELECT rowid FROM items WHERE id IN ({placeholders(scores)}))""",
        (wanted.dated, *scores))}


def _nudge(c: sqlite3.Connection, wanted: Wanted, scores: dict[str, float], facts: dict[str, dict], on_date: set[str],
           past: dict[str, float]) -> None:
    """Add to the fused scores what else is known about each item."""
    # Whichever way an item was found, being dated the month asked for outweighs how well its words match:
    # every statement says "statement", only one is for that month.
    for item_id in on_date:
        scores[item_id] += DATE_BONUS
    # What was opened from this search before is the best sign of what is wanted now.
    for item_id, weight in past.items():
        if item_id in scores:
            scores[item_id] += LEARNED_BONUS * weight
    kept = kept_bonus(c)
    for item_id, item in facts.items():
        scores[item_id] += _boost(wanted.text, item, wanted.partial, kept)
        # Saved in the month asked for is a weaker sign than being dated then: a May statement arrives in June.
        if wanted.months and item_id not in on_date and item["created_at"].startswith(wanted.months):
            scores[item_id] += DATE_BONUS / 2


def _rows(c: sqlite3.Connection, wanted: Wanted, found: _Found, page: list[str]) -> list[dict]:
    """The items on the page, each with how it matched and the passage that shows it."""
    items = {r["id"]: dict(r) for r in c.execute(
        f"SELECT {ITEM_COLUMNS} FROM items i {ITEM_JOINS} WHERE i.id IN ({placeholders(page)})", page)}
    match = wanted.loose if found.some else wanted.match
    in_keyword = {*found.keyword, *found.some, *found.mail, *found.about}
    passages: dict[str, str] = {}
    if match and in_keyword.intersection(page):
        try:
            passages = snippets(c, page, match)
        except sqlite3.OperationalError:
            pass
    texts = embeddings.chunks([(i, found.meaning[i]) for i in page if i in found.meaning and i not in passages])
    out = []
    for item_id in page:
        row = items.get(item_id)
        if row is None:
            continue
        by_keyword, by_meaning = item_id in in_keyword, item_id in found.meaning
        row["match"] = "both" if by_keyword and by_meaning else "keyword" if by_keyword else "meaning"
        row["snippet"] = passages.get(item_id) or (
            chunk_snippet(texts.get((item_id, found.meaning[item_id]), "")) if by_meaning else None)
        out.append(row)
    return out


def _rerank(q: str, rows: list[dict], on_date: set[str] = frozenset(), chosen: set[str] = frozenset(),
            weight: float = 1.0) -> None:
    """Reorder the first results in place by how well each answers the query; see rerank.py. Each is read as its
    title, the snippet that matched and its opening text; without the snippet the reranker does worse than none.

    The two orders are blended: the reranker's alone put the right note first more often for questions, but lost
    exact-title lookups, where keyword evidence is the better judge. `weight` is how much the reranker's counts."""
    # Not loaded yet means still starting: this search isn't held up for it.
    if not rerank.available() or not rerank.loaded():
        return
    top = rows[:RERANK_DEPTH]
    wanted = q.strip().lower()
    # The search is an item's title: it was asked for by name, and it is already first.
    if top[0]["title"].strip().lower() == wanted:
        return
    texts = [f"{r['title']}\n{(r['snippet'] or '').replace(HIT_START, '').replace(HIT_END, '')} {r['preview'] or ''}"[:700]
             for r in top]
    try:
        marks = rerank.scores(q, texts)
    except Exception:
        log.exception("reranking failed; keeping the fused order")
        return
    final = {i: 1 / (RERANK_K + i) for i in range(len(top))}
    for rank, i in enumerate(sorted(final, key=lambda i: -marks[i])):
        final[i] += weight / (RERANK_K + rank)
    # The reranker can't tell that "2019 10 20" is October, so items dated the month asked for stay ahead.
    # Nor does it know what was opened from this search before.
    order = sorted(final, key=lambda i: (top[i]["title"].strip().lower() != wanted, top[i]["id"] not in chosen,
                                         top[i]["id"] not in on_date, -final[i]))
    rows[:len(top)] = [top[i] for i in order]


class _EmailShare:
    value = 0.0
    at = float("-inf")


def kept_bonus(c: sqlite3.Connection) -> float:
    """The nudge for items that aren't email, by how much of this library is email; counted every few minutes."""
    share = tenant.state("email_share", _EmailShare)
    if time.monotonic() - share.at > EMAIL_SHARE_EVERY:
        total, mail = c.execute(
            "SELECT count(*), count(*) FILTER (WHERE source = 'gmail') FROM items WHERE trashed_at IS NULL").fetchone()
        share.value, share.at = (mail / total if total else 0.0), time.monotonic()
    return KEPT_BONUS_PER_SHARE * max(0.0, share.value - 0.25)


def _boost(q: str, row: dict, partial: bool = False, kept: float = 0.0) -> float:
    """Small nudges on top of rank fusion: the query in the title, pinned items and recent items come first.

    One rank step near the top is worth about 1/3600, so these reorder near-ties without overriding relevance."""
    boost = 0.0
    title = (row.get("title") or "").lower()
    words = content_terms([w for w in re.findall(r"\w+", q.lower()) if len(w) > 1])
    if words and title:
        title_words = set(re.findall(r"\w+", title))
        # Whole words (and plurals) only: "car" shouldn't count as in the title "Dental care".
        hits = sum(bool({w, w + "s", w + "es"} & title_words) for w in words)
        last = words[-1]
        if partial and not {last, last + "s", last + "es"} & title_words and any(t.startswith(last) for t in title_words):
            hits += 1
        if hits == len(words) and re.search(rf"\b{re.escape(q.lower().strip())}", title):
            boost += 0.006
        else:
            boost += 0.003 * hits / len(words)
    if row.get("pinned"):
        boost += 0.002
    # Where email is most of a library, a dozen emails on a subject outrank the one document someone kept about it.
    if row.get("source") and row["source"] != "gmail":
        boost += kept
    try:
        age_days = (datetime.now(UTC) - datetime.fromisoformat(row["updated_at"])).days
        boost += 0.002 * 0.5 ** (max(age_days, 0) / 180)
    except (KeyError, TypeError, ValueError):
        pass
    return boost
