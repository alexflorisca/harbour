"""What goes with a person or an event: the next events with them, open tasks that name them, and notes about them.

Nothing here is stored. It is worked out when a person or an event is opened, from what the rest of the library already
knows: who notes are about (entities.py), who the calendar has as guests, and the names in tasks and titles."""

import re
from collections.abc import Collection
from dataclasses import replace
from datetime import date, datetime, timedelta

from . import contacts, entities, gmail_index, listing, mentions, task_about, task_needs, tasks, unrelated
from .db import connect, placeholders

# A few of each: enough to know what matters before meeting someone, with the rest a search away.
FEW = 3
# More guests than this and what is known about each of them says nothing about the event.
SMALL = 10
# A note goes with an event only when it is from around then: an old one about someone coming is about something else.
AROUND = timedelta(days=365)


def with_person(contact_id: str) -> dict | None:
    """For someone's sheet. None when they are gone."""
    shown = contacts.person(contact_id)
    if not shown:
        return None
    p = contacts.by_id().get(shown["id"]) or next((_by_address()[a] for a in shown["emails"] if a in _by_address()), shown)
    book = contacts.by_name_alone()
    notes = _notes([p], book)
    return {
        "events": _events(p, book),
        "tasks": mentions.in_tasks(_tasks([p], book)),
        "notes": listing.list_by_ids(notes[:FEW]),
        "more_notes": len(notes) > FEW,
    }


def with_event(title: str, guests: list[str], series: str | None, own_note: str | None, event_id: str | None = None,
               start: str | None = None) -> dict:
    """For an event: `guests` are addresses, `series` the id its repeats share, and `own_note` the meeting note the
    event already shows. `named` are people its title names who aren't guests, and `mail` is whose email to show, with
    how many of them a conversation needs to be between. When its title names an organisation that writes to the user,
    `organisations`, `emails` and `files` are what there is from it around the time the event is at, `start`. `event_id` is for leaving out what the person said doesn't go
    with it."""
    refused = unrelated.to(unrelated.event(series or event_id)) if series or event_id else frozenset()
    book = contacts.by_name_alone()
    known, me = _by_address(), contacts.Me()
    there = [known.get(g) or {"id": f"mail:{g}", "name": g, "given": "", "family": "", "emails": [g]} for g in guests]
    invited = [p for p in there if not me.is_(p)]
    named = [p for p in _named(title, invited, book) if not unrelated.is_person(p, refused)
             and not me.is_(p) and not me.called(p, title)]
    people = list({p["id"]: p for p in [*invited, *named]}.values())
    if len(people) > SMALL:
        people = []
    day = date.fromisoformat(start[:10]) if start else date.today()
    earlier = _earlier_notes(series) if series else []
    notes = [n for n in dict.fromkeys([*earlier, *_notes(people, book, day)])
             if n != own_note and f"item:{n}" not in refused]
    addresses = [a for p in people for a in p["emails"]][:20]
    # Someone coming who writes from an organisation's address is who to look for.
    what = task_about.in_title(title, refused)
    what = replace(what, senders=[s for s in what.senders if not set(addresses) & set(s.addresses)])
    theirs = task_needs.of_organisations(what, day) if what.senders else {"organisations": [], "emails": [], "files": []}
    return {
        **theirs,
        "named": [{"id": p["id"], "name": p["name"]} for p in named],
        "tasks": mentions.in_tasks(_tasks(people, book, refused, what.senders)),
        "notes": listing.list_by_ids(notes[:FEW]),
        "mail": {"addresses": addresses, "between": 1 if len(people) < 3 else (len(people) + 1) // 2} if addresses else None,
    }


def _by_address() -> dict[str, dict]:
    return {a: p for p in contacts.known() for a in p["emails"]}


def _named(title: str, invited: list[dict], book: dict[str, list[dict]]) -> list[dict]:
    """Who the title names, less the guests: "Lunch with Sam" with a Sam invited means that Sam, whoever else is one."""
    there = {p["id"] for p in invited}
    names = {n for p in invited for n in (p["given"].lower(), *_words(p["name"])[:1]) if n}
    return [p for p in contacts.called_in(title, book) if p["id"] not in there and p["given"].lower() not in names
            and not names & {n.lower() for n in p.get("nicknames") or []}]


def _words(text: str) -> list[str]:
    return text.lower().replace("@", " ").replace(".", " ").split()


def _pages(people: list[dict], book: dict[str, list[dict]]) -> dict[str, list[str]]:
    """The entities that are each of these people, by the person's id: their full name's, and the first name's when
    alone it means them."""
    wanted: dict[str, list[str]] = {}
    for p in people:
        if p["given"] and p["family"]:
            wanted.setdefault(entities.key_for(f"{p['given']} {p['family']}"), []).append(p["id"])
        for name in {p["given"] or p["name"], *(p.get("nicknames") or [])}:
            if (meant := contacts.meant_by(name, book)) and meant["id"] == p["id"]:
                wanted.setdefault(entities.key_for(name), []).append(p["id"])
    out: dict[str, list[str]] = {}
    if not wanted:
        return out
    with connect() as c:
        found: dict[str, list[str]] = {}
        for r in c.execute(f"SELECT id, key FROM entities WHERE kind = 'person' AND hidden = 0 "
                           f"AND key IN ({placeholders(wanted)})", list(wanted)):
            found.setdefault(r["key"], []).append(r["id"])
    for key, ids in found.items():
        # Two pages for one first name are two people already told apart by what notes say.
        if len(ids) == 1:
            for person in wanted[key]:
                out.setdefault(person, []).extend(ids)
    return out


def _notes(people: list[dict], book: dict[str, list[dict]], around: date | None = None) -> list[str]:
    """The person's own notes and files about these people: those about most of them first, then the newest.

    A first name in passing says little: long articles are full of them. So a note is about someone when its title calls
    them by a name that means them, or it has their full name. With `around`, the day of an event, that full name has to
    be in the title too, and the note be from within a year: much paperwork has someone's name on it."""
    pages = _pages(people, book)
    if not pages:
        return []
    ids = {e for own in pages.values() for e in own}
    text = "'' AS body_text, '' AS extracted_text" if around else "i.body_text, untext(i.extracted_text) AS extracted_text"
    with connect() as c:
        rows = c.execute(
            f"""SELECT i.id, i.title, {text}, i.created_at,
                       coalesce(i.edited_at, i.created_at) AS at, group_concat(ie.entity_id, ' ') AS pages
                FROM item_entities ie JOIN items i ON i.id = ie.item_id
                WHERE ie.entity_id IN ({placeholders(ids)}) AND i.trashed_at IS NULL
                GROUP BY i.id ORDER BY at DESC""", list(ids)).fetchall()
    if around:
        rows = [r for r in rows if any(abs(date.fromisoformat(r[k][:10]) - around) <= AROUND for k in ("at", "created_at"))]
    of = {p["id"]: (_full_name(p), unrelated.ids("item", unrelated.to(unrelated.person(p)))) for p in people if p["id"] in pages}
    count: dict[str, int] = {}
    for r in rows:
        linked = set(r["pages"].split())
        titled = {p["id"] for p in contacts.called_in(r["title"] or "", book)}
        count[r["id"]] = sum(1 for id_, (name, refused) in of.items() if linked & set(pages[id_]) and r["id"] not in refused
                             and (id_ in titled or (name and name.search(entities.item_text(r)))))
    # Sorting keeps the newest first among those about as many.
    return sorted((i for i, n in count.items() if n), key=lambda i: -count[i])


def _full_name(p: dict) -> re.Pattern | None:
    if not (p["given"] and p["family"]):
        return None
    return re.compile(rf"(?<!\w){re.escape(p['given'])}\s+{re.escape(p['family'])}(?!\w)", re.IGNORECASE)


def _earlier_notes(series: str) -> list[str]:
    """Notes from the last times a repeating meeting was held, newest first. Google names each time after its series."""
    from . import meetings

    start = f"{series}_"
    with connect() as c:
        return [r[0] for r in c.execute(
            "SELECT id FROM items WHERE source = ? AND trashed_at IS NULL AND substr(source_ref, 1, length(?)) = ? "
            "ORDER BY created_at DESC LIMIT ?", (meetings.SOURCE, start, start, FEW))]


def _tasks(people: list[dict], book: dict[str, list[dict]], refused: Collection[str] = (),
           senders: Collection[task_about.Sender] = ()) -> list[dict]:
    """Open tasks that name one of these people or organisations, or were made from an email with one of the
    people. `refused` are those that don't go with the event asked about."""
    if not people and not senders:
        return []
    open_tasks = [t for t in tasks.list_tasks() if f"task:{t['id']}" not in refused]
    made_from = {t["id"]: (t["item_id"], gmail_index.thread_of(t["link"])) for t in open_tasks}
    not_theirs = {p["id"]: unrelated.ids("task", unrelated.to(unrelated.person(p))) for p in people}
    wanted = {unrelated.org(s.name) for s in senders}
    of_them = {i for i, a in task_about.about(open_tasks).items() if wanted & {unrelated.org(s.name) for s in a.senders}} \
        if wanted else set()
    # Those someone's tasks were taken away from are asked about on their own, so the rest is one question.
    whole = [p for p in people if not not_theirs[p["id"]]]
    from_mail = _with_mail(made_from, [a for p in whole for a in p["emails"]])
    for p in people:
        if not_theirs[p["id"]]:
            from_mail |= _with_mail(made_from, p["emails"]) - not_theirs[p["id"]]
    return [t for t in open_tasks if t["id"] in from_mail or t["id"] in of_them
            or any(t["id"] not in not_theirs.get(p["id"], (t["id"],)) for p in contacts.called_in(t["text"], book))][:FEW]


def _with_mail(made_from: dict[str, tuple[str | None, str | None]], addresses: list[str]) -> set[str]:
    """Which tasks came from an email with one of these addresses, given the item and the conversation of each."""
    items, threads = ({x for x in kind if x} for kind in zip(*made_from.values(), strict=True)) if made_from else ((), ())
    if not addresses or not (items or threads):
        return set()
    with connect() as c:
        rows = c.execute(
            f"""SELECT DISTINCT g.item_id, g.thread_id FROM gmail_messages g JOIN gmail_addresses a ON a.message_id = g.id
                WHERE (g.item_id IN ({placeholders(items)}) OR g.thread_id IN ({placeholders(threads)}))
                AND a.address IN ({placeholders(addresses)})""", (*items, *threads, *addresses)).fetchall()
    found_items, found_threads = {r["item_id"] for r in rows} - {None}, {r["thread_id"] for r in rows}
    return {id_ for id_, (item, thread) in made_from.items() if item in found_items or thread in found_threads}


def made_from_email(thread_id: str) -> dict:
    """What the user has already made from an email conversation, so it isn't made twice: tasks, done ones too, events, and
    receipts. Tasks other people made on a list they share are about their own mail."""
    with connect() as c:
        emails = {r["id"]: r["item_id"] for r in c.execute("SELECT id, item_id FROM gmail_messages WHERE thread_id = ?", (thread_id,))}
        events = [dict(r) for r in c.execute(
            "SELECT id, account AS account_id, title, start, all_day FROM calendar_events WHERE made_from LIKE '%/' || ? "
            "ORDER BY start", (thread_id,))]
        receipts = [r[0] for r in c.execute(
            f"SELECT id FROM items WHERE source = 'receipt' AND trashed_at IS NULL AND source_ref IN ({placeholders(emails)}) "
            "ORDER BY created_at", list(emails))] if emails else []
    items = set(emails.values()) - {None}
    made = [t for t in [*tasks.list_tasks(), *tasks.list_tasks(done=True)] if not t.get("shared_by")
            and (gmail_index.thread_of(t["link"]) == thread_id or t["item_id"] in items)]
    # A repeating event is made once.
    once = {unrelated.event(e["id"]): {**e, "all_day": bool(e["all_day"])} for e in reversed(events)}
    return {"tasks": mentions.in_tasks(made), "events": list(once.values())[::-1], "receipts": listing.list_by_ids(receipts)}


def _over(end: str) -> bool:
    at = datetime.fromisoformat(end)
    # An all-day event's end is the day after its last.
    return at.date() <= date.today() if len(end) == 10 else at.astimezone() <= datetime.now().astimezone()


def _events(p: dict, book: dict[str, list[dict]]) -> list[dict]:
    """The next events with someone: they're a guest, or the title names them. One that repeats is there once."""
    with connect() as c:
        rows = c.execute("SELECT account, id, title, start, end, all_day, guests FROM calendar_events "
                         "WHERE coalesce(end, start) >= ? ORDER BY start LIMIT 5000",
                         ((date.today() - timedelta(days=1)).isoformat(),)).fetchall()
    addresses, known = set(p["emails"]), _by_address()
    called = {n.lower() for n in (p["given"] or p["name"], *(p.get("nicknames") or [])) if n}
    refused = unrelated.to(unrelated.person(p))
    out: list[dict] = []
    listed, without = set(), set()
    for r in rows:
        title = r["title"].casefold()
        if title in listed or (title, r["guests"]) in without or _over(r["end"] or r["start"]):
            continue
        guests = r["guests"].split()
        if not addresses & set(guests) and not (any(n in title for n in called) and p["id"] in {
                x["id"] for x in _named(r["title"], [known[g] for g in guests if g in known], book)}):
            without.add((title, r["guests"]))
            continue
        if unrelated.event(r["id"]) in refused:
            continue
        listed.add(title)
        out.append({"id": r["id"], "account_id": r["account"], "title": r["title"], "start": r["start"],
                    "all_day": bool(r["all_day"])})
        if len(out) == FEW:
            break
    return out
