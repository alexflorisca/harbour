"""Things kept outside notes, found by the words of a search or a question: calendar events, tasks, reminders,
contacts, and whatever each module keeps (bank transactions, plants, habits, meals). So "when did we stop the
antibiotics?" finds the calendar event that says so, though the item search never sees it.

A record is a dict: `kind` ("event", "task", ...), `id`, `title`, `date` (ISO, or None), `text` (more detail, for
matching and for Ask to read) and `link` (a path in the app, or a web address). Providers return candidates for a
list of words, newest first; `find` ranks them by how many of the words each one mentions."""

import logging
import math
import re
from calendar import month_name
from collections.abc import Callable
from datetime import UTC, date, datetime
from urllib.parse import urlencode

from . import contacts, gcal, google_people, shared_lists
from .db import connect, day_of
from .search.vocabulary import vocabulary

log = logging.getLogger(__name__)

# Words that say nothing about what is being looked for.
STOPWORDS = set("""a an the and or but if of to in on at by for with from into onto over under about after before
what when where which who whom whose why how does did do done is are was were be been being will would could should
can may might must shall has have had having i me my mine we us our ours you your yours he him his she her hers it its
they them their theirs this that these those there here then than also just very too so not no yes any some all more
most last first next ago yet ever still again much many long time times day days date get got find tell know show
give need want say said please remind remember happen happened""".split())

PER_KIND = 4
MOST = 8

Provider = Callable[[list[str]], list[dict]]


def stem(word: str) -> str:
    """A word's base, close enough to match "stopped" to "stop" and "creams" to "cream"."""
    w = word.lower().replace("’", "'")
    if w.endswith("'s"):
        w = w[:-2]
    w = w.strip("'")
    for suffix in ("ing", "ed"):
        if w.endswith(suffix) and len(w) - len(suffix) >= 3:
            w = w[: -len(suffix)]
            if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "lsz":
                w = w[:-1]
            return w
    if re.search(r"(ss|x|z|ch|sh)es$", w):
        return w[:-2]
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    return w


def _tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)?", (text or "").lower())


def keywords(text: str) -> list[str]:
    """The words of a search or question that say what it is about, as written, less any possessive."""
    seen, found = set(), []
    for word in _tokens(text):
        base = stem(word)
        if len(base) < 3 or word in STOPWORDS or base in STOPWORDS or base in seen or word.isdigit():
            continue
        seen.add(base)
        found.append(re.split("['’]", word)[0])
    return found


def _mentions(word: str, have: set[str], tokens: list[str]) -> bool:
    base = stem(word)
    # A word being typed ("stero") matches the start of one written out, and a longer word matches inside one
    # run together, as banks write payees ("courts" in "Northcourts-Svc").
    return base in have or (len(word) >= 3 and any(t.startswith(word) for t in tokens)) or (
        len(base) >= 5 and any(base in t for t in tokens))


def weights(words: list[str]) -> dict[str, float]:
    """How much each word says: a word few notes use ("dentist") counts for more than a common one ("find"),
    by inverse document frequency over the library's words."""
    try:
        _, freq = vocabulary().get()
        with connect() as c:
            total = c.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    except Exception:  # noqa: BLE001 - without counts every word counts the same
        return dict.fromkeys(words, 1.0)
    out = {}
    for w in words:
        df = max(freq.get(w, 0), freq.get(stem(w), 0))
        # The counts are kept for a while, so after many are deleted a word can seem to be in more than there are.
        out[w] = math.log((max(total, df) + 1) / (df + 1)) + 1
    return out


def score(words: list[str], text: str, weight: dict[str, float] | None = None) -> float:
    """The share of `words` that `text` mentions, each word counted by its weight (equal without weights)."""
    if not words:
        return 0.0
    tokens = _tokens(text)
    have = {stem(t) for t in tokens}
    weight = weight or {}
    total = sum(weight.get(w, 1.0) for w in words)
    return sum(weight.get(w, 1.0) for w in words if _mentions(w, have, tokens)) / total


def enough(words: list[str]) -> float:
    """The weighted share of the words a match must mention: all of one, else more than half, so the words that
    say most decide (a match on "sam" alone doesn't answer "sam dentist" when dentist is the rarer word)."""
    return 1.0 if len(words) <= 1 else 0.55


def like(columns: list[str], words: list[str]) -> tuple[str, list[str]]:
    """SQL that keeps rows where any of `columns` holds any of the words (by base, so "stopped" finds "stop"),
    for providers to narrow their tables before `find` ranks the rows."""
    parts, params = [], []
    for w in words:
        base = stem(w)
        for col in columns:
            parts.append(f"{col} LIKE ?")
            params.append(f"%{base}%")
    # No words: every row, as the meaning index reads them all.
    return "(" + " OR ".join(parts or ["1"]) + ")", params


def _providers() -> list[tuple[str, Provider]]:
    from . import modules

    found: list[tuple[str, Provider]] = [("events", events), ("tasks", _tasks), ("reminders", _reminders),
                                         ("contacts", _contacts)]
    for m in modules.on():
        if m.records:
            found.append((m.name, m.records))
    return found


MEANING_SCORE = 0.6


def find(text: str, most: int = MOST, per_kind: int = PER_KIND, kinds: set[str] | None = None,
         meaning: bool = True, by_date: bool = False) -> list[dict]:
    """Records that match `text`, best first, each with its `score` (the weighted share of the words it mentions,
    or MEANING_SCORE for a match by meaning alone) and `similarity` (by meaning, 0 when unknown). A provider that
    fails is left out: records add to search and Ask, and are never needed by them.

    A record mentioning too few of the words still counts when it is among the closest by meaning: a bank's
    "GARAGE LTD REF 4471" for "how much did the garage repair cost". Ties are broken by meaning.

    With `by_date`, for a list someone reads, the ones of a kind that have every word come in date order among
    themselves: events still to come first, soonest first, then the latest of the rest."""
    words = keywords(text)
    if not words:
        return []
    sims = _similarities(text) if meaning else {}
    order = {k: n for n, k in enumerate(sorted(sims, key=lambda k: -sims[k])[:20])}
    ranked = _by_words(words, sims, order, None if by_date else per_kind, kinds)
    # Records close in meaning, though they share no words ("sunnies" and "Buy sunglasses"), count as part
    # matches; one that also matched by words keeps that score.
    if sims:
        have = {(r["kind"], r["id"]) for r in ranked}
        from . import record_index

        for r in record_index.by_meaning(text):
            if (r["kind"], r["id"]) not in have and (not kinds or r["kind"] in kinds):
                ranked.append({**r, "score": MEANING_SCORE, "meaning_rank": order.get((r["kind"], r["id"]))})
    # Best match first, then closest in meaning; among equals each provider's order (newest first) stands.
    ranked.sort(key=lambda r: (-round(r["score"], 6), -round(r.get("similarity", 0.0), 4)))
    if by_date:
        ranked = _in_date_order(ranked, words)
    return _spread(ranked, per_kind)[:most]


def _in_date_order(ranked: list[dict], words: list[str]) -> list[dict]:
    """The same order, with the records of each kind trading places among themselves. Those named by the words come
    before those that only mention them, and a repeating event is listed once, at its next time or its latest."""
    now = datetime.now(UTC)
    today = datetime.combine(date.today(), datetime.min.time(), UTC)

    def when(r: dict) -> datetime:
        at = datetime.fromisoformat(r["date"])
        return at if at.tzinfo else at.replace(tzinfo=UTC)

    def order(r: dict) -> tuple:
        ahead = r["kind"] == "event" and when(r) >= today
        seconds = (when(r) - today).total_seconds()
        return score(words, r["title"]) < 1, not ahead, seconds if ahead else -seconds

    full: dict[str, list[dict]] = {}
    for r in ranked:
        if r["score"] >= 1 and r.get("date"):
            full.setdefault(r["kind"], []).append(r)
    placed = {kind: iter(sorted(rs, key=order)) for kind, rs in full.items()}
    out, seen = [], set()
    for r in ranked:
        r = next(placed[r["kind"]]) if r["score"] >= 1 and r.get("date") else r
        title = " ".join(_tokens(r["title"]))
        if r["kind"] != "event" or title not in seen:
            out.append(r)
        if r["kind"] == "event":
            seen.add(title)
    return out


def _similarities(text: str) -> dict[tuple, float]:
    """How close in meaning each record is to `text`, by (kind, id). Empty when that can't be worked out."""
    try:
        from . import record_index

        return record_index.similarities(text)
    except Exception:  # noqa: BLE001
        log.exception("records: meaning search failed")
        return {}


def _by_words(words: list[str], sims: dict[tuple, float], order: dict[tuple, int], per_kind: int | None,
              kinds: set[str] | None) -> list[dict]:
    """Every provider's records that mention enough of the words, or some of them while close in meaning."""
    weight = weights(words)
    need = enough(words) - 1e-9
    closest = {k for k, n in order.items() if n < CLOSEST}
    found: list[dict] = []
    for name, provider in _providers():
        try:
            candidates = provider(words)
        except Exception:  # noqa: BLE001
            log.exception("records: %s failed", name)
            continue
        counted: dict[str, int] = {}
        for r in candidates:
            if kinds and r["kind"] not in kinds:
                continue
            key = (r["kind"], r["id"])
            s = score(words, f"{r['title']} {r.get('text') or ''}", weight)
            near = s > 0 and key in closest and sims[key] >= NEAR_SIMILARITY
            if (s >= need or near) and (per_kind is None or counted.get(r["kind"], 0) < per_kind * 3):
                counted[r["kind"]] = counted.get(r["kind"], 0) + 1
                found.append({**r, "score": max(s, MEANING_SCORE) if near and s < need else s,
                              "similarity": sims.get(key, 0.0), "meaning_rank": order.get(key)})
    return found


def _spread(ranked: list[dict], per_kind: int) -> list[dict]:
    """The best of each kind. A repeating event ("Flight home" every visit) keeps two places, so other records
    still get theirs."""
    kept: list[dict] = []
    per: dict[str, int] = {}
    same: dict[tuple, int] = {}
    for r in ranked:
        title = (r["kind"], " ".join(_tokens(r["title"])))
        if per.get(r["kind"], 0) < per_kind and same.get(title, 0) < SAME_TITLE:
            per[r["kind"]] = per.get(r["kind"], 0) + 1
            same[title] = same.get(title, 0) + 1
            kept.append(r)
    return kept


SAME_TITLE = 2


# A record that mentions some of the words counts if it is among this many closest by meaning, this close.
CLOSEST = 3
NEAR_SIMILARITY = 0.5
# Search lists records above the notes, so only the ones likely to be the answer: every word, close in meaning,
# most of the words and not far off, or one of the two closest by meaning. Measured on a real library: right
# answers by meaning alone sat at 0.61-0.65, among unrelated records at 0.60-0.64, so a bar alone can't tell them
# apart; the right one was nearly always among the two closest. Ask reads the weaker ones too, among its items.
PROMINENT_SIMILARITY = 0.65
TOP_MEANING = 2
TOP_MEANING_SIMILARITY = 0.6


def prominent(r: dict) -> bool:
    sim = r.get("similarity", 0.0)
    rank = r.get("meaning_rank")
    return (r["score"] >= 1 or sim >= PROMINENT_SIMILARITY or (r["score"] >= 0.7 and sim >= 0.55)
            or (rank is not None and rank < TOP_MEANING and sim >= TOP_MEANING_SIMILARITY))


# The core's own records.


def events(words: list[str]) -> list[dict]:
    """Events kept by gcal.sync; before the first sync, Google's own search."""
    if gcal.synced():
        where, params = like(["title", "description", "location"], words)
        with connect() as c:
            rows = c.execute(f"SELECT * FROM calendar_events WHERE {where} ORDER BY start DESC "
                             f"LIMIT {300 if words else 100000}", params).fetchall()
        found = [{"id": r["id"], "title": r["title"], "all_day": bool(r["all_day"]), "start": r["start"],
                  "location": r["location"], "description": r["description"], "account_id": r["account"]} for r in rows]
    elif words:
        found = gcal.search(words)
    else:
        found = []
    out = []
    for e in found:
        when = e["start"][:10] if e["all_day"] else e["start"][:16].replace("T", " ")
        detail = [f"When: {when}" + (" (all day)" if e["all_day"] else "")]
        if e.get("location"):
            detail.append(f"Where: {e['location']}")
        if e.get("description"):
            detail.append(e["description"][:1500])
        out.append({"kind": "event", "id": e["id"], "title": e["title"], "date": e["start"],
                    "text": "\n".join(detail), "link": gcal.page_of(e["id"], e.get("account_id") or "")})
    return out


def _tasks(words: list[str]) -> list[dict]:
    # Imported here since it needs this module, by way of what goes with a task.
    from . import task_watch

    where, params = like(["text"], words)

    def read(only: str | None) -> list[dict]:
        kept, given = (f"{where} AND list = ? COLLATE NOCASE", [*params, only]) if only else (where, params)
        with connect() as c:
            return [dict(r) for r in c.execute(
                f"SELECT id, text, due, time, list, done, done_at, created_at FROM tasks WHERE {kept} "
                f"ORDER BY COALESCE(done_at, due, created_at) DESC LIMIT {300 if words else 100000}", given)]

    found = []
    waiting = task_watch.waiting()
    for r in shared_lists.gather(read):
        detail = [f"Added: {day_of(r['created_at'])}"]
        if r["due"]:
            detail.append(f"Due: {r['due']}" + (f" at {r['time']}" if r["time"] else ""))
        detail.append(f"Done: {day_of(r['done_at'])}" if r["done"] and r["done_at"] else "Done" if r["done"] else "Not done yet")
        if r["id"] in waiting and not r["done"]:
            detail.append(f"Waiting for {waiting[r['id']] or 'someone'} to reply")
        if r["list"]:
            detail.append(f"List: {r['list']}" + (f", shared by {r['shared_by']}" if r.get("shared_by") else ""))
        found.append({"kind": "task", "id": r["id"], "title": r["text"], "text": "\n".join(detail),
                      "date": (r["done_at"] if r["done"] else None) or r["due"] or r["created_at"],
                      "link": f"/tasks?task={r['id']}"})
    return found


def _reminders(words: list[str]) -> list[dict]:
    where, params = like(["r.text"], words)
    with connect() as c:
        rows = c.execute(f"SELECT r.id, r.text, r.due, r.done, r.item_id, i.title FROM reminders r JOIN items i "
                         f"ON i.id = r.item_id AND i.trashed_at IS NULL WHERE {where} ORDER BY r.due DESC "
                         f"LIMIT {200 if words else 100000}",
                         params).fetchall()
    return [{"kind": "reminder", "id": r["id"], "title": r["text"], "date": r["due"], "link": f"/?item={r['item_id']}",
             "text": f"Reminder for: {r['due']}\n{'Done' if r['done'] else 'Not done yet'}\nOn the note: {r['title'] or 'Untitled'}"}
            for r in rows]


def _contacts(words: list[str]) -> list[dict]:
    where, params = like(["name", "nicknames", "org", "title", "emails", "phones"], words)
    with connect() as c:
        rows = c.execute(f"SELECT id, name, nicknames, org, title, phones, emails, birthday FROM contacts "
                         f"WHERE source != '{google_people.GONE}' AND {where} "
                         f"LIMIT {200 if words else 100000}",
                         params).fetchall()
    people = contacts.by_id()
    found, seen = [], set()
    for r in rows:
        # Someone in Google Contacts and on the phone is one person, with what both say about them.
        p = people.get(r["id"])
        if p:
            r = {**p, "nicknames": ", ".join(p["nicknames"]), "emails": ", ".join(p["emails"])}
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        detail = [f"{label}: {r[col]}" for label, col in (("Also called", "nicknames"), ("Works at", "org"),
                  ("Job", "title"), ("Phone", "phones"), ("Email", "emails")) if r[col]]
        if r["birthday"]:
            month, day = r["birthday"].split("-")[-2:]
            detail.append(f"Birthday: {int(day)} {month_name[int(month)]}")
        found.append({"kind": "contact", "id": r["id"], "title": r["name"] or r["emails"] or "Contact", "date": None,
                      "text": "\n".join(detail), "link": "/contacts?" + urlencode({"contact": r["id"]})})
    return found
