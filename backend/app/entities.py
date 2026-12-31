"""People, organisations, places and things the user's items are about, found automatically.

The local model reads each of the user's own items (notes, documents, voice memos, scans) and names what it is
about. Emails and Drive files are far too many to read that way, so they join a page by mentioning its name, found
with the keyword index when the page is shown.
"""

import hashlib
import json
import logging
import re
import sqlite3

from . import contacts, items, listing, namesakes, titles
from .config import get_settings
from .db import connect, kv_get, kv_set, new_id, now, placeholders, transaction
from .first_names import ALSO_WORDS, FIRST_NAMES

log = logging.getLogger(__name__)

KINDS = ("person", "org", "place", "thing")
MAX_INPUT_CHARS = 1500
MAX_PER_ITEM = 8
# Shown on items and matched in tasks only once they connect at least this many items: one mention links nothing.
MIN_ITEMS = 2
# Items synced from elsewhere: too many for the model, found by name instead.
SYNCED = ("drive", "gmail")
# A note being typed is read once it has been left alone for this long, not on every autosave.
NOTE_DELAY_SECONDS = 90

PROMPT = (
    "List the specific people, organisations, places and things this text is about, the ones someone might look "
    "up later. One per line as KIND: name, where KIND is PERSON, ORG, PLACE or THING. THING is a particular object, "
    "service or subject such as \"boiler\", \"car insurance\" or \"passport\", not a general word like \"time\" or "
    "\"meeting\". Write each name as it appears in the text, without titles like Mr or Dr. At most 8. If there are "
    "none, reply NONE."
)
EXAMPLES = [
    (
        "Called British Gas about the boiler. Engineer Dave is coming Tuesday. Warranty runs to March 2027.",
        "ORG: British Gas\nTHING: boiler\nPERSON: Dave\nTHING: warranty",
    ),
    (
        "Dinner with Sarah and Tom at Dishoom in Kings Cross. Sarah recommended the book Piranesi.",
        "PERSON: Sarah\nPERSON: Tom\nORG: Dishoom\nPLACE: Kings Cross\nTHING: Piranesi",
    ),
    ("Remember to drink more water and go to bed earlier.", "NONE"),
]
LINE = re.compile(r"^\s*[-*\d.)]*\s*(PERSON|ORG|PLACE|THING)\s*:\s*(.+?)\s*$", re.IGNORECASE)
KIND_OF = {"PERSON": "person", "ORG": "org", "PLACE": "place", "THING": "thing"}
HONORIFIC = re.compile(r"^(?:mr|mrs|ms|miss|dr|prof|sir)\.?\s+", re.IGNORECASE)
# Words too vague to be worth a page, whatever the model says.
VAGUE = {
    "me", "i", "you", "we", "they", "he", "she", "it", "someone", "everyone", "people", "person", "thing", "things",
    "time", "today", "tomorrow", "week", "day", "home", "work", "meeting", "call", "email", "note", "notes", "list",
    "task", "tasks", "idea", "ideas", "stuff", "money", "info", "information", "none", "break", "breaks", "plan",
    "plans", "project", "update", "details", "order", "account", "payment", "policy", "proposal", "pricing", "price",
    "appointment", "booking", "document", "documents", "file", "message", "phone", "number", "address", "form",
}
# A web address names nothing: "docs.google.com" isn't about Google.
WEB_ADDRESS = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
# A one-word thing found in more than this share of all items is too common to connect anything meaningfully.
COMMON_SHARE = 0.015


def available() -> bool:
    s = get_settings()
    return s.entities == "local" and s.auto_titles == "local"


def key_for(name: str) -> str:
    """How names are matched: "Dr. Patel", "Patel's" and "patel" are the same."""
    k = HONORIFIC.sub("", name.strip())
    k = re.sub(r"['’]s$", "", k)
    k = re.sub(r"^the\s+", "", k, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", k).strip(" .,;:!?\"'").lower()


def item_text(row: sqlite3.Row | dict) -> str:
    return "\n\n".join(t for t in (row["title"], row["body_text"], row["extracted_text"]) if t).strip()


def digest(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


def read_names(text: str) -> list[tuple[str, str]]:
    """(kind, name) pairs the local model finds in the text, keeping only names that really appear in it."""
    text = text[:MAX_INPUT_CHARS]
    messages = [{"role": "system", "content": PROMPT}]
    for said, reply in EXAMPLES:
        messages += [{"role": "user", "content": said}, {"role": "assistant", "content": reply}]
    messages.append({"role": "user", "content": text})
    reply = titles.generate(messages, max_new_tokens=120)
    lowered = text.lower()
    found: dict[str, tuple[str, str]] = {}
    for line in reply.splitlines():
        if not (m := LINE.match(line)):
            continue
        name = HONORIFIC.sub("", m[2].strip(" .,;:\"'"))
        key = key_for(name)
        # A name the text doesn't contain is the model making things up.
        if len(key) < 2 or key in VAGUE or len(name) > 60 or not _mentions_key(lowered, key):
            continue
        found.setdefault(key, (KIND_OF[m[1].upper()], name))
    return list(found.values())[:MAX_PER_ITEM]


def too_common(c: sqlite3.Connection, kind: str, key: str) -> bool:
    if kind != "thing" or " " in key:
        return False
    total = c.execute("SELECT count(*) FROM items WHERE trashed_at IS NULL").fetchone()[0]
    if total < 200:
        return False
    try:
        df = c.execute("SELECT count(*) FROM items_fts WHERE items_fts MATCH ?", (_name_match(key),)).fetchone()[0]
    except sqlite3.OperationalError:
        return False
    return df / total > COMMON_SHARE


def _entity_id(c: sqlite3.Connection, kind: str, name: str) -> tuple[str, bool]:
    """The entity for this name, created if new; and whether it was."""
    key = key_for(name)
    if row := c.execute("SELECT id FROM entities WHERE key = ? ORDER BY created_at LIMIT 1", (key,)).fetchone():
        return row["id"], False
    entity_id = new_id()
    c.execute("INSERT INTO entities (id, key, name, kind, created_at) VALUES (?, ?, ?, ?, ?)",
              (entity_id, key, name, kind, now()))
    return entity_id, True


def _starts_sentence(text: str, at: int) -> bool:
    gap = text[max(0, at - 200):at]
    before = gap.rstrip()
    return not before or before[-1] in ".!?" or "\n" in gap[len(before):]


def _written_as_name(text: str, first: str) -> str | None:
    """The first name as written in the text, capitalised as names are. A name that is also an everyday word
    ("Will", "Mark") counts only away from the start of a sentence."""
    for m in re.finditer(rf"(?<!\w){re.escape(first.capitalize())}(?!\w)", text):
        if first in ALSO_WORDS and _starts_sentence(text, m.start()):
            continue
        return m[0]
    return None


def _known_firsts(c: sqlite3.Connection) -> set[str]:
    return {r[0].split()[0] for r in c.execute("SELECT key FROM entities WHERE kind = 'person'")} | {
        r[0] for r in c.execute("SELECT DISTINCT key FROM bare_names")}


def _names_in(c: sqlite3.Connection, text: str, read: list[tuple[str, str]]) -> dict[str, tuple[str, str]]:
    """Every name in the text by key: those the model read, then known names written in it, since the model
    misses names now and then."""
    people = {r[0] for r in c.execute("SELECT key FROM entities WHERE kind = 'person'")}
    book = contacts.by_full_name()
    # First names of people in the address book. Those known only from mail count when they look like first
    # names, so a correspondent called "Apple Support" doesn't turn every "Apple" into a person.
    book_firsts = {k for k, ps in contacts.by_first_name().items()
                   if any(p["source"] != "email" for p in ps) or k in FIRST_NAMES}
    firsts = _known_firsts(c) | book_firsts
    found: dict[str, tuple[str, str]] = {}
    for kind, name in read:
        key = key_for(name)
        # The model sometimes calls a person an organisation or a thing.
        if key in people or key in book or key in firsts or key in FIRST_NAMES:
            kind = "person"
        if not too_common(c, kind, key):
            found.setdefault(key, (kind, name))
    lowered = text.lower()
    for e in c.execute("SELECT key, kind, name FROM entities WHERE kind != 'person' OR key LIKE '% %' "
                       "GROUP BY key").fetchall():
        if len(e["key"]) >= 3 and e["key"] in lowered and _mentions_key(lowered, e["key"]):
            found.setdefault(e["key"], (e["kind"], e["name"]))
    # Full names from the address book, written out.
    for key, person in book.items():
        if key not in found and key.split()[-1] in lowered and _mentions_key(lowered, key):
            found[key] = ("person", f"{person['given']} {person['family']}")
    # A known first name on its own, not as part of a full name already found.
    taken = {k.split()[0] for k, v in found.items() if v[0] == "person" and " " in k}
    for first in firsts - taken - set(found):
        if len(first) >= 3 and (written := _written_as_name(text, first)):
            found[first] = ("person", written)
    return found


def _discover(c: sqlite3.Connection, first: str, item_id: str) -> None:
    """When a first name is first seen, find it in the user's earlier items too: the model may have missed it."""
    full = [r[0] for r in c.execute("SELECT key FROM entities WHERE kind = 'person' AND key LIKE ?", (first + " %",))]
    try:
        rows = c.execute(
            f"SELECT i.id, i.title, i.body_text, untext(i.extracted_text) AS extracted_text FROM items_fts f JOIN items i ON i.rowid = f.rowid "
            f"WHERE items_fts MATCH ? AND i.trashed_at IS NULL AND i.id != ? "
            f"AND i.source NOT IN ({placeholders(SYNCED)}) LIMIT 500",
            (_name_match(first), item_id, *SYNCED)).fetchall()
    except sqlite3.OperationalError:
        return
    for r in rows:
        text = item_text(r)
        if (written := _written_as_name(text, first)) and not any(_mentions_key(text.lower(), k) for k in full):
            c.execute("INSERT OR IGNORE INTO bare_names (item_id, key, name) VALUES (?, ?, ?)", (r["id"], first, written))


def scan_item(item_id: str) -> None:
    """Read what an item is about and record it, unless its text hasn't changed since it was last read."""
    with connect() as c:
        row = c.execute("SELECT id, title, body_text, untext(extracted_text) AS extracted_text, source, trashed_at FROM items WHERE id = ?",
                        (item_id,)).fetchone()
        if not row or row["trashed_at"] or row["source"] in SYNCED:
            return
        text = item_text(row)
        seen = c.execute("SELECT digest FROM entity_scans WHERE item_id = ?", (item_id,)).fetchone()
    if seen and seen["digest"] == digest(text):
        return
    read = read_names(text) if len(text) >= 20 else []
    with transaction() as c:
        if not c.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
            return
        known = _known_firsts(c)
        # Names this item no longer has still need their groups redone.
        firsts = {r[0] for r in c.execute("SELECT key FROM bare_names WHERE item_id = ?", (item_id,))}
        c.execute("DELETE FROM item_entities WHERE item_id = ?", (item_id,))
        c.execute("DELETE FROM bare_names WHERE item_id = ?", (item_id,))
        found = _names_in(c, text, read)
        bare = {k: v for k, v in found.items() if v[0] == "person" and " " not in k}
        created = []
        for key, (kind, name) in found.items():
            if key in bare:
                continue
            entity_id, new = _entity_id(c, kind, name)
            c.execute("INSERT OR IGNORE INTO item_entities (item_id, entity_id) VALUES (?, ?)", (item_id, entity_id))
            if new:
                created.append(entity_id)
            if kind == "person":
                firsts.add(key.split()[0])
        for key, (_, name) in bare.items():
            firsts.add(key)
            # "Dave Smith rang. Dave said…": the first name is the full name's, when only one full name has it.
            full = [k for k, v in found.items() if v[0] == "person" and k.startswith(key + " ")]
            if len(full) == 1:
                c.execute("INSERT OR IGNORE INTO item_entities (item_id, entity_id) VALUES (?, ?)",
                          (item_id, _entity_id(c, "person", found[full[0]][1])[0]))
            elif not full:
                # A first name alone could be any of several people: placed by regrouping, below.
                c.execute("INSERT OR IGNORE INTO bare_names (item_id, key, name) VALUES (?, ?, ?)", (item_id, key, name))
        for entity_id in created:
            _link_earlier(c, entity_id)
        for first in firsts - known:
            _discover(c, first, item_id)
        for first in firsts:
            namesakes.regroup(c, first)
        c.execute("INSERT OR REPLACE INTO entity_scans (item_id, digest) VALUES (?, ?)", (item_id, digest(text)))
        # Entities nothing mentions any more go, unless hidden, so a hidden one stays hidden if it comes back.
        c.execute("DELETE FROM entities WHERE hidden = 0 AND id NOT IN (SELECT entity_id FROM item_entities)")


def regroup_all() -> None:
    """Regroup the first names whose people in the address book changed: someone added, renamed or writing more.
    Scanning an item already regroups the names in it, and a regroup of every name takes minutes and asks the
    local model about close calls again."""
    book = contacts.by_first_name()
    done = json.loads(kv_get("regrouped_book") or "{}")
    with connect() as c:
        firsts = [r[0] for r in c.execute("SELECT DISTINCT key FROM bare_names")]
    for first in firsts:
        known = [namesakes.RULES, book.get(first, [])]
        seen = hashlib.sha256(json.dumps(known, sort_keys=True, default=str).encode()).hexdigest()
        if done.get(first) == seen:
            continue
        with transaction() as c:
            namesakes.regroup(c, first)
            c.execute("DELETE FROM entities WHERE hidden = 0 AND id NOT IN (SELECT entity_id FROM item_entities)")
        done[first] = seen
        kv_set("regrouped_book", json.dumps(done))


def _link_earlier(c: sqlite3.Connection, entity_id: str) -> None:
    """Link a newly found name to the user's own items read before it was known."""
    e = c.execute("SELECT name, key FROM entities WHERE id = ?", (entity_id,)).fetchone()
    if len(e["key"]) < 3:
        return
    try:
        rows = c.execute(
            f"SELECT i.id, i.title, i.body_text, untext(i.extracted_text) AS extracted_text FROM items_fts f JOIN items i ON i.rowid = f.rowid "
            f"WHERE items_fts MATCH ? AND i.trashed_at IS NULL AND i.source NOT IN ({placeholders(SYNCED)}) "
            f"LIMIT 200", (_name_match(e["name"]), *SYNCED)).fetchall()
    except sqlite3.OperationalError:
        return
    for r in rows:
        if _mentions_key(item_text(r).lower(), e["key"]):
            c.execute("INSERT OR IGNORE INTO item_entities (item_id, entity_id) VALUES (?, ?)", (r["id"], entity_id))


def queue(c: sqlite3.Connection, item_id: str, source: str | None, kind: str | None = None) -> None:
    """Queue reading an item's people and things, after a pause for a note that is still being typed."""
    if not available() or source in SYNCED:
        return
    if c.execute("SELECT 1 FROM jobs WHERE type = 'entities' AND item_id = ? AND status = 'pending'", (item_id,)).fetchone():
        return
    items.enqueue(c, "entities", item_id, priority=-3)
    if kind == "note":
        c.execute(
            "UPDATE jobs SET run_after = strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now', ?) "
            "WHERE type = 'entities' AND item_id = ? AND status = 'pending'",
            (f"+{NOTE_DELAY_SECONDS} seconds", item_id),
        )


def backfill() -> int:
    """Queue every item of the user's own that hasn't been read, or has changed since. Returns how many."""
    if not available():
        return 0
    with connect() as c:
        waiting = {r[0] for r in c.execute("SELECT item_id FROM jobs WHERE type = 'entities' AND status = 'pending'")}
        scans = {r["item_id"]: r["digest"] for r in c.execute("SELECT item_id, digest FROM entity_scans")}
        todo = [
            r["id"] for r in c.execute(
                f"SELECT id, title, body_text, untext(extracted_text) AS extracted_text FROM items WHERE trashed_at IS NULL "
                f"AND source NOT IN ({placeholders(SYNCED)}) ORDER BY updated_at DESC", SYNCED)
            if r["id"] not in waiting and scans.get(r["id"]) != digest(item_text(r))
        ]
    for start in range(0, len(todo), 500):
        with transaction() as c:
            for item_id in todo[start:start + 500]:
                items.enqueue(c, "entities", item_id, priority=-3)
    return len(todo)


# ---------- reading them back ----------

COUNTED = """SELECT e.id, e.name, e.kind, count(ie.item_id) AS count FROM entities e
             JOIN item_entities ie ON ie.entity_id = e.id JOIN items i ON i.id = ie.item_id AND i.trashed_at IS NULL
             WHERE e.hidden = 0 {where} GROUP BY e.id HAVING count(ie.item_id) >= ? ORDER BY count DESC, e.name"""


# As COUNTED for every entity: counting from the links alone, and checking each item is live through its index,
# is several times faster than starting from the items.
LISTED = """SELECT e.id, e.name, e.kind, n.count FROM (
              SELECT ie.entity_id, count(*) AS count FROM item_entities ie
              JOIN items i INDEXED BY items_live ON i.id = ie.item_id AND i.trashed_at IS NULL
              GROUP BY ie.entity_id HAVING count(*) >= ?) n
            JOIN entities e ON e.id = n.entity_id
            WHERE e.hidden = 0 {where} ORDER BY n.count DESC, e.name"""


def listed(q: str = "", limit: int = 500) -> list[dict]:
    """Entities that connect at least two items, most connected first; with `q`, those whose name contains it."""
    where, args = "", []
    if q.strip():
        where, args = "AND e.key LIKE ?", [f"%{key_for(q)}%"]
    with connect() as c:
        return _labelled(c, [dict(r) for r in c.execute(LISTED.format(where=where) + " LIMIT ?",
                                                        (MIN_ITEMS, *args, limit))])


def _labelled(c: sqlite3.Connection, rows: list[dict]) -> list[dict]:
    """Adds what tells apart two people (or things) with the same name, like "British Gas" for one of two Daves."""
    found = namesakes.labels(c, [r["id"] for r in rows])
    return [{**r, "label": found.get(r["id"])} for r in rows]


def _name_match(name: str) -> str:
    words = [w for w in re.sub(r"[^\w'\-]", " ", name).split() if w]
    return "{title body extracted summary} : \"" + " ".join(words).replace('"', "") + '"'


def mentions(name: str, exclude: set[str], limit: int = 20, also: str | None = None) -> list[str]:
    """Items whose text has this name in it (and `also`, when given), best matches first: how emails and Drive
    files join a page."""
    if not name.strip():
        return []
    match = _name_match(name) + (" AND " + _name_match(also) if also else "")
    with connect() as c:
        try:
            rows = c.execute(
                "SELECT f.item_id FROM items_fts f JOIN items i ON i.rowid = f.rowid "
                "WHERE items_fts MATCH ? AND i.trashed_at IS NULL ORDER BY rank LIMIT ?",
                (match, limit + len(exclude)),
            ).fetchall()
        except sqlite3.OperationalError:
            return []
    return [r["item_id"] for r in rows if r["item_id"] not in exclude][:limit]


def get(entity_id: str) -> dict:
    """Everything about one entity: the items about it, others that mention it, matching tasks, coming dates and
    the entities it most often appears with."""
    from . import tasks

    with connect() as c:
        e = c.execute("SELECT id, name, kind, hidden FROM entities WHERE id = ?", (entity_id,)).fetchone()
        if not e:
            raise items.NotFound(entity_id)
        tagged = [r["item_id"] for r in c.execute(
            "SELECT ie.item_id FROM item_entities ie JOIN items i ON i.id = ie.item_id AND i.trashed_at IS NULL "
            "WHERE ie.entity_id = ? ORDER BY i.created_at DESC", (entity_id,))]
        together = [dict(r) for r in c.execute(
            """SELECT e.id, e.name, e.kind, count(*) AS count FROM item_entities a
               JOIN item_entities b ON b.item_id = a.item_id AND b.entity_id != a.entity_id
               JOIN entities e ON e.id = b.entity_id AND e.hidden = 0
               WHERE a.entity_id = ? GROUP BY e.id HAVING count(*) >= 2 ORDER BY count DESC LIMIT 8""", (entity_id,))]
        dates = [dict(r) for r in c.execute(
            f"""SELECT r.id, r.item_id, r.due, r.text FROM reminders r
                WHERE r.done = 0 AND r.due >= date('now', '-3 days') AND r.item_id IN ({placeholders(tagged)})
                ORDER BY r.due LIMIT 10""", tagged)] if tagged else []
        together = _labelled(c, together)
        label = namesakes.labels(c, [entity_id]).get(entity_id)
    known = listed()
    open_tasks = [t for t in tasks.list_tasks() if any(x["id"] == entity_id for x in in_text(t["text"], known))]
    person = contacts.contact_for(e["name"]) if e["kind"] == "person" else None
    # With two Daves, an email is this Dave's only if it also names what sets him apart.
    found = listing.list_by_ids(mentions(e["name"], set(tagged), also=label))
    if person:
        # Their own mail, found by address, stands in for mail that merely has the name in it.
        found = [i for i in found if i["source"] != "gmail"]
    return {
        **dict(e),
        "hidden": bool(e["hidden"]),
        "label": label or (person["org"] if person else None) or None,
        "contact": {k: person[k] for k in ("name", "org", "title", "emails", "phones", "photo", "sent", "received",
                                           "last_at", "source")} if person else None,
        "emails": listing.list_by_ids(contacts.emails_with(person["emails"])) if person else [],
        "items": listing.list_by_ids(tagged[:100]),
        "mentions": found,
        "tasks": open_tasks[:20],
        "dates": dates,
        "together": together,
    }


def _mentions_key(text: str, key: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(key)}(?!\w)", text.lower()) is not None


def in_text(text: str, known: list[dict] | None = None) -> list[dict]:
    """Known entities named in a piece of text, such as a task or a calendar event, longest names first.

    A person named by first name only is included when only one known person has it, or when the text also names
    something from one of their worlds: "Ask Dave about the school fair" means the school's Dave."""
    known = known if known is not None else listed()
    lowered = WEB_ADDRESS.sub(" ", text).lower()
    hits = [e for e in known if (e["kind"] != "person" or " " in key_for(e["name"]))
            and _mentions_key(lowered, key_for(e["name"]))]
    named = {key_for(e["name"]).split()[0] for e in hits if e["kind"] == "person"}
    by_first: dict[str, list[dict]] = {}
    for e in known:
        first = key_for(e["name"]).split()[0] if e["kind"] == "person" and e["name"].strip() else None
        if first and first not in named and len(first) >= 3 and _mentions_key(lowered, first):
            by_first.setdefault(first, []).append(e)
    if by_first:
        sure = {e["id"] for e in hits}
        with connect() as c:
            for group in by_first.values():
                if len(group) == 1:
                    hits.append(group[0])
                    continue
                fits = [(len(_world(c, e["id"]) & sure), e) for e in group]
                fits.sort(key=lambda f: -f[0])
                if fits[0][0] and fits[0][0] > fits[1][0]:
                    hits.append(fits[0][1])
    return sorted(hits, key=lambda e: -len(e["name"]))


def _world(c: sqlite3.Connection, entity_id: str) -> set[str]:
    return {r[0] for r in c.execute(
        """SELECT DISTINCT b.entity_id FROM item_entities a JOIN item_entities b ON b.item_id = a.item_id
           WHERE a.entity_id = ? AND b.entity_id != ?""", (entity_id, entity_id))}


def set_hidden(entity_id: str, hidden: bool) -> None:
    with transaction() as c:
        if not c.execute("UPDATE entities SET hidden = ? WHERE id = ?", (int(hidden), entity_id)).rowcount:
            raise items.NotFound(entity_id)


def shared(item_id: str, others: list[str]) -> dict[str, list[str]]:
    """For each of `others`, the names of entities it shares with `item_id`."""
    if not others:
        return {}
    with connect() as c:
        rows = c.execute(
            f"""SELECT b.item_id, e.name FROM item_entities a JOIN item_entities b ON b.entity_id = a.entity_id
                JOIN entities e ON e.id = a.entity_id AND e.hidden = 0
                WHERE a.item_id = ? AND b.item_id IN ({placeholders(others)})""", (item_id, *others)).fetchall()
    out: dict[str, list[str]] = {}
    for r in rows:
        out.setdefault(r["item_id"], []).append(r["name"])
    return out
