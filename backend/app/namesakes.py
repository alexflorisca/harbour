"""Telling apart people who share a first name.

Every note that calls someone just "Dave" is grouped with the notes that share his world: the other people,
organisations and things named alongside him, and what the notes are about. Full names ("Dave Smith") anchor a
group. The grouping is redone over all of a name's notes whenever one of them changes, so the answer doesn't depend
on the order notes were written in.

Splitting one person in two quietly loses connections, which is worse than a mixed page, so notes are kept together
unless they form clearly separate groups. A note too vague to place between two clear groups is left unlinked, and
the local model is asked only when a note fits two groups about equally well.
"""

import logging
import math
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from . import titles
from .db import new_id, now, placeholders

log = logging.getLogger(__name__)

# Cosine between two notes below which they are about different things, and above which they are about the same.
# Measured with bge-base on short notes: same topic about 0.55-0.65, unrelated 0.35-0.48.
TOPIC_FAR = 0.38
TOPIC_NEAR = 0.6
# How alike two groups must be, on average over their notes, to be one person.
SAME_GROUP = 0.3
# How much better one group must fit a lone note than the next for no question to be asked.
MARGIN = 0.1

# Raised when the grouping changes, so names already grouped are done again once.
RULES = 2

ASK = (
    "You decide whether two notes mention the same person. Answer with one word: YES if they clearly do, NO if "
    "they clearly don't, UNSURE otherwise."
)
# Which kinds of name best tell two people apart, best first.
RANK = {"org": 0, "place": 1, "person": 2, "thing": 3}
# Answers already given, so regrouping doesn't ask about the same pair of notes again.
_asked: dict[tuple[str, str, str], bool] = {}


def vectors(item_ids: list[str]) -> dict[str, np.ndarray]:
    """What each item is about, as a normalised meaning vector, for items that have one."""
    from . import embeddings

    return embeddings.centroids(item_ids) if embeddings.semantic_available() and item_ids else {}


# Notes per first name regrouped at once; older first-name mentions beyond this keep the person they have.
MAX_NOTES = 300


def _alike(c: sqlite3.Connection, first: str, item_ids: list[str],
           worlds: dict[str, set[str]] | None = None) -> np.ndarray:
    """How alike each pair of these notes is: the other names they share, each weighted by how rare it is, plus
    or minus a little for being about the same or different things. `worlds` gives the names around members that
    aren't notes: a contact's company, say."""
    n = len(item_ids)
    pos = {i: k for k, i in enumerate(item_ids)}
    names: dict[str, list[int]] = {}
    for member, entity_ids in (worlds or {}).items():
        for e in entity_ids:
            names.setdefault(e, []).append(pos[member])
    for start in range(0, n, 500):
        chunk = item_ids[start:start + 500]
        # Other people with the same first name are left out: they'd make every Dave look alike.
        for r in c.execute(
            f"""SELECT ie.item_id, ie.entity_id FROM item_entities ie JOIN entities e ON e.id = ie.entity_id
                WHERE ie.item_id IN ({placeholders(chunk)})
                AND NOT (e.kind = 'person' AND (e.key = ? OR e.key LIKE ?))""", (*chunk, first, first + " %")):
            names.setdefault(r[1], []).append(pos[r[0]])
    score = np.zeros((n, n), dtype=np.float32)
    if names:
        everyone = list(names)
        counts = dict(c.execute(
            f"SELECT entity_id, count(*) FROM item_entities WHERE entity_id IN ({placeholders(everyone)}) "
            "GROUP BY entity_id", everyone).fetchall())
        has = np.zeros((n, len(everyone)), dtype=np.float32)
        for col, e in enumerate(everyone):
            has[names[e], col] = 1
        # A name shared by few items says more than one shared by many.
        weight = np.array([1 / math.log2(1 + max(counts.get(e, 1), 1)) for e in everyone], dtype=np.float32)
        score += (has * weight) @ has.T
    vecs = vectors(item_ids)
    if vecs:
        rows = [pos[i] for i in vecs]
        v = np.vstack([vecs[i] for i in vecs])
        cos = v @ v.T
        score[np.ix_(rows, rows)] += np.where(cos >= TOPIC_NEAR, 0.5, np.where(cos < TOPIC_FAR, -0.5, 0))
    return score


def _contact_world(c: sqlite3.Connection, person: dict) -> set[str]:
    """The names a contact comes with: their company, and the organisation their email address belongs to."""
    from . import contacts
    from .entities import key_for

    ids: set[str] = set()
    if person["org"]:
        ids |= {r[0] for r in c.execute("SELECT id FROM entities WHERE key = ? AND kind != 'person'",
                                        (key_for(person["org"]),))}
    for address in person["emails"]:
        if label := contacts.domain_label(address):
            ids |= {r[0] for r in c.execute(
                "SELECT id FROM entities WHERE kind != 'person' AND replace(key, ' ', '') = ?", (label,))}
    return ids


@dataclass(eq=False)
class Group:
    """The notes thought to be about one person."""

    person: str | None = None  # the entity's id, "new:<key>\t<name>" for a contact with no page yet, None if unknown
    rows: list[int] = field(default_factory=list)  # where its members are in the likeness table
    loose: list[str] = field(default_factory=list)  # its notes that give the first name alone
    mail: int = 0  # emails to and from them


def regroup(c: sqlite3.Connection, first: str) -> None:
    """Group every note that names someone by this first name alone, and link each group to one person."""
    mentioned = [r[0] for r in c.execute(
        "SELECT m.item_id FROM bare_names m JOIN items i ON i.id = m.item_id AND i.trashed_at IS NULL "
        "WHERE m.key = ? ORDER BY i.updated_at DESC LIMIT ?", (first, MAX_NOTES))]
    if not mentioned:
        return
    full = {r[0]: r[1] for r in c.execute(
        "SELECT id, key FROM entities WHERE kind = 'person' AND key LIKE ?", (first + " %",))}
    anchored = _anchors(c, first, list(full))
    notes = list(dict.fromkeys([*(i for ids in anchored.values() for i in ids), *mentioned]))
    known = _contacts_called(first, {key: person for person, key in full.items()})
    members = notes + list(known)
    alike = _alike(c, first, members, {member: _contact_world(c, contact) for member, (_, contact) in known.items()})
    groups = _merge(_starting_groups(members, anchored, known, mentioned), alike)
    _save(c, first, mentioned, _place_lone_notes(c, first, groups, alike, members, len(notes)))


def _anchors(c: sqlite3.Connection, first: str, people: list[str]) -> dict[str, list[str]]:
    """The notes that give each person's full name. They are fixed points: only first-name-only mentions move
    between groups."""
    anchored = {p: [r[0] for r in c.execute(
        "SELECT ie.item_id FROM item_entities ie JOIN items i ON i.id = ie.item_id AND i.trashed_at IS NULL "
        "WHERE ie.entity_id = ? AND ie.item_id NOT IN (SELECT item_id FROM bare_names WHERE key = ?) "
        "ORDER BY i.updated_at DESC LIMIT ?", (p, first, MAX_NOTES))] for p in people}
    return {p: ids for p, ids in anchored.items() if ids}


def _contacts_called(first: str, by_key: dict[str, str]) -> dict[str, tuple[str, dict]]:
    """Everyone in the address book with this first name, each with who they are as a group's `person`. They are
    distinct people even before any note names them in full, so each joins as a stand-in member carrying their
    world."""
    from . import contacts
    from .entities import key_for

    known: dict[str, tuple[str, dict]] = {}
    for contact in contacts.by_first_name().get(first, []):
        name = f"{contact['given']} {contact['family']}"
        key = key_for(name)
        known.setdefault("contact:" + contact["id"], (by_key.get(key) or f"new:{key}\t{name}", contact))
    return known


def _starting_groups(members: list[str], anchored: dict[str, list[str]], known: dict[str, tuple[str, dict]],
                     mentioned: list[str]) -> list[Group]:
    """A group for each person known by their full name, and one for each note that gives only the first name."""
    pos = {member: row for row, member in enumerate(members)}
    named = {person: Group(person, [pos[i] for i in ids]) for person, ids in anchored.items()}
    for member, (person, contact) in known.items():
        group = named.setdefault(person, Group(person))
        group.rows.append(pos[member])
        group.mail += contact["sent"] + contact["received"]
    placed = {i for ids in anchored.values() for i in ids}
    return [*named.values(), *(Group(rows=[pos[i]], loose=[i]) for i in mentioned if i not in placed)]


def _merge(groups: list[Group], alike: np.ndarray) -> list[Group]:
    """Average-linkage grouping, with each pair of groups' summed likeness kept up to date as groups merge. A note
    that bridges two worlds joins one of them without merging the two."""
    k = len(groups)
    member_of = np.zeros((k, len(alike)), dtype=np.float32)
    for g, group in enumerate(groups):
        member_of[g, group.rows] = 1
    sums = member_of @ alike @ member_of.T
    sizes = member_of.sum(axis=1)
    live = np.ones(k, dtype=bool)
    named = np.array([bool(g.person) for g in groups])
    while True:
        avg = sums / np.outer(sizes, sizes)
        blocked = ~np.outer(live, live) | np.outer(named, named) | np.eye(k, dtype=bool)
        avg[blocked] = -np.inf
        pair = _closest(groups, avg)
        if not pair:
            return [g for g, alive in zip(groups, live) if alive]
        x, y = pair
        sums[x, :] += sums[y, :]
        sums[:, x] += sums[:, y]
        sizes[x] += sizes[y]
        live[y] = False
        named[x] = named[x] or named[y]
        a, b = groups[x], groups[y]
        a.person = a.person or b.person
        a.rows += b.rows
        a.loose += b.loose


def _closest(groups: list[Group], avg: np.ndarray) -> tuple[int, int] | None:
    """The two groups most alike, of those alike enough to be one person and not torn between two."""
    candidates = np.flatnonzero(np.triu(avg >= SAME_GROUP))
    for flat in candidates[np.argsort(-avg.flat[candidates], kind="stable")]:
        x, y = divmod(int(flat), len(groups))
        if not _torn(groups, avg, x, y) and not _torn(groups, avg, y, x):
            return x, y
    return None


def _torn(groups: list[Group], avg: np.ndarray, x: int, y: int) -> bool:
    """Whether lone note x fits about as well somewhere that doesn't belong with y: then it isn't grouped here
    but settled later."""
    if groups[x].person or len(groups[x].loose) != 1:
        return False
    rival = avg[y] < SAME_GROUP
    rival[[x, y]] = False
    best = avg[x][rival].max(initial=-np.inf)
    return bool(best >= 0 and avg[x, y] - best < MARGIN)


def _place_lone_notes(c: sqlite3.Connection, first: str, groups: list[Group], alike: np.ndarray,
                      members: list[str], n_notes: int) -> list[Group]:
    """Add each note still on its own to the clear group it fits best. Returns the groups to link to people."""
    def in_notes(group: Group) -> bool:
        return bool(group.loose) or any(row < n_notes for row in group.rows)

    def fit(row: int, group: Group) -> float:
        return float(alike[row, group.rows].mean())

    # Groups seen in notes. A contact nobody has written about yet takes a lone note only on positive evidence.
    clear = [g for g in groups if (g.person and in_notes(g)) or len(g.loose) >= 2]
    waiting = [g for g in groups if g.person and not in_notes(g)]
    apart: list[Group] = []
    for lone in (g for g in groups if not g.person and len(g.loose) == 1):
        [row], [note] = lone.rows, lone.loose
        fits = sorted([(f, g) for g in clear if (f := fit(row, g)) >= 0]
                      + [(f, g) for g in waiting if (f := fit(row, g)) > 0], key=lambda f: -f[0])
        if not fits:
            apart.append(lone)
        elif len(fits) == 1 or fits[0][0] - fits[1][0] >= MARGIN:
            fits[0][1].loose.append(note)
        elif likelier := _likelier(c, first, note, fits[0][1], fits[1][1], members):
            likelier.loose.append(note)
    if not clear and len(apart) > 1:
        # No clear groups at all: lone notes have nothing to set them apart, so they're one person.
        apart = [Group(loose=[i for g in apart for i in g.loose])]
    # A lone note that fits no clear group is kept apart until more notes show whether it's someone new.
    # Contacts still without a note come back too, and are left as they are.
    return clear + waiting + apart


def _likelier(c: sqlite3.Connection, first: str, note: str, a: Group, b: Group, members: list[str]) -> Group | None:
    """Which of two groups a note belongs to when it fits both about as well. None leaves it unlinked."""
    # Someone the user is in touch with far more often is the likelier one.
    more, less = (a, b) if a.mail >= b.mail else (b, a)
    if more.mail >= 10 and more.mail >= 5 * max(1, less.mail):
        return more
    # Small models lean towards yes, so a yes counts only if the other group gets a no.
    yes = [g for g in (a, b) if _same_person(c, first, note, [members[row] for row in g.rows])]
    return yes[0] if len(yes) == 1 else None


def _save(c: sqlite3.Connection, first: str, mentioned: list[str], groups: list[Group]) -> None:
    """Point each first-name mention at its group's person, keeping existing people (with their pages and hidden
    state) for groups made of mostly the same notes as before."""
    current = {r[0]: {x[0] for x in c.execute("SELECT item_id FROM item_entities WHERE entity_id = ?", (r[0],))}
               for r in c.execute("SELECT id FROM entities WHERE kind = 'person' AND key = ?", (first,))}
    names = dict(c.execute("SELECT item_id, name FROM bare_names WHERE key = ?", (first,)).fetchall())
    if mentioned:
        c.execute(f"""DELETE FROM item_entities WHERE item_id IN ({placeholders(mentioned)}) AND entity_id IN (
                          SELECT id FROM entities WHERE kind = 'person' AND (key = ? OR key LIKE ?))""",
                  (*mentioned, first, first + " %"))
    for g in sorted((g for g in groups if g.loose), key=lambda g: -len(g.loose)):
        person = g.person
        if person and person.startswith("new:"):
            # A contact's first mention in a note: they get a page under their full name.
            key, name = person[4:].split("\t")
            row = c.execute("SELECT id FROM entities WHERE key = ? AND kind = 'person'", (key,)).fetchone()
            person = row[0] if row else new_id()
            if not row:
                c.execute("INSERT INTO entities (id, key, name, kind, created_at) VALUES (?, ?, ?, 'person', ?)",
                          (person, key, name, now()))
        if not person:
            loose = set(g.loose)
            person = max(current, key=lambda p: len(current[p] & loose), default=None)
            if person and current[person] & loose:
                del current[person]
            else:
                person = new_id()
                name = Counter(names.get(i, first.capitalize()) for i in g.loose).most_common(1)[0][0]
                c.execute("INSERT INTO entities (id, key, name, kind, created_at) VALUES (?, ?, ?, 'person', ?)",
                          (person, first, name, now()))
        c.executemany("INSERT OR IGNORE INTO item_entities (item_id, entity_id) VALUES (?, ?)",
                      [(i, person) for i in g.loose])


def _around(text: str, name: str, width: int = 220) -> str:
    m = re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE)
    start = max(0, (m.start() if m else 0) - width // 2)
    return text[start:start + width].strip()


def _same_person(c: sqlite3.Connection, first: str, note: str, group: list[str]) -> bool:
    from .entities import item_text

    group = [i for i in group if not i.startswith("contact:")]
    if not group:
        return False
    other = group[-1]
    if (note, other, first) in _asked:
        return _asked[(note, other, first)]
    rows = {r["id"]: item_text(r) for r in c.execute(
        "SELECT id, title, body_text, untext(extracted_text) AS extracted_text FROM items WHERE id IN (?, ?)", (note, other))}
    name = first.capitalize()
    prompt = (f"Note A: {_around(rows.get(note, ''), name)}\n\nNote B: {_around(rows.get(other, ''), name)}\n\n"
              f"Is the {name} in note A the same person as the {name} in note B?")
    try:
        reply = titles.generate([{"role": "system", "content": ASK}, {"role": "user", "content": prompt}],
                                max_new_tokens=4)
    except Exception:
        log.exception("couldn't ask whether two %s are the same", name)
        return False
    if len(_asked) >= 10_000:
        # Kept for the life of the server; a fresh start of the list costs only a few questions asked again.
        _asked.clear()
    _asked[(note, other, first)] = answer = reply.strip().upper().startswith("YES")
    return answer


def labels(c: sqlite3.Connection, entity_ids: list[str]) -> dict[str, str]:
    """For people and things sharing a name with another, what sets each apart: the name most often seen with it
    and never with the others, preferring organisations and places, which say most about who someone is."""
    if not entity_ids:
        return {}
    marks = placeholders(entity_ids)
    global _label_cache
    version = (c.execute("PRAGMA database_list").fetchone()["file"],
               c.execute("SELECT n FROM entities_version").fetchone()[0])
    held = _label_cache
    if held[0] != version:
        held = _label_cache = (version, {})
    cache = held[1]
    keys = {r["key"] for r in c.execute(
        f"""SELECT e.key FROM entities e WHERE e.key IN (SELECT key FROM entities WHERE id IN ({marks}))
            AND e.hidden = 0 AND EXISTS (SELECT 1 FROM item_entities ie WHERE ie.entity_id = e.id)
            GROUP BY e.key HAVING count(*) > 1""", entity_ids)}
    out: dict[str, str] = {}
    for key in keys:
        if key not in cache:
            cache[key] = _key_labels(c, key)
        out.update(cache[key])
    return out


# Labels of each shared name, worked out once for each entities_version: the largest take tens of milliseconds.
_label_cache: tuple[tuple, dict[str, dict[str, str]]] = ((), {})


def _key_labels(c: sqlite3.Connection, key: str) -> dict[str, str]:
    out: dict[str, str] = {}
    group = [r[0] for r in c.execute(
        "SELECT id FROM entities e WHERE key = ? AND hidden = 0 "
        "AND EXISTS (SELECT 1 FROM item_entities ie WHERE ie.entity_id = e.id)", (key,))]
    worlds = {g: Counter() for g in group}
    for g in group:
        for r in c.execute(
            """SELECT e.name, e.kind FROM item_entities a JOIN item_entities b ON b.item_id = a.item_id
               JOIN entities e ON e.id = b.entity_id AND e.key != ? WHERE a.entity_id = ?""", (key, g)):
            worlds[g][(r["name"], r["kind"])] += 1
    for g in group:
        others = set().union(*(set(worlds[o]) for o in group if o != g))
        own = [(n, kind, count) for (n, kind), count in worlds[g].items() if (n, kind) not in others]
        if own:
            own.sort(key=lambda x: (RANK.get(x[1], 3), -x[2], x[0]))
            out[g] = own[0][0]
    return out
