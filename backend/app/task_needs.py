"""What helps get a task done, for when it's opened: who to ring, the emails about it, and the notes and files that go
with it. Who and what it is about is worked out in task_about.py.

Only a clear match is shown. A task with something wrong beside it is worse than one with nothing."""

import re
from collections.abc import Collection
from datetime import UTC, date, datetime, timedelta

from . import contacts, gmail_attachments, gmail_index, listing, records, task_about, unrelated
from .db import connect, placeholders
from .task_about import About, Email, Sender, share

FEW = 3
MOST_FILES = 2
_READ = 60
_READ_CHARS = 6000
# Of three words or more, how much of them a title must have, by weight. Of fewer, all.
_MOST_OF = 0.75
# A number is one to ring when the words before it say so.
_TO_RING = re.compile(r"\b(?:call|phone|tel|telephone|ring|speak|contact|helpline|lines?|freephone)\b[^\n]{0,60}$", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w+/.-])(?:\+|\(?0)[\d\s()-]{8,18}\d(?![\w/-])")
_NUMBER_WITHIN = timedelta(days=2 * 365)
# Where a document says whose it is.
_TOP = 1500
_BUYING = re.compile(r"^\W*(?:buy|get|order|pick up|grab)\b", re.IGNORECASE)
# What a title can add to the one word a task has and still be about just that: "Passport number", not "Garden party".
_PLAIN = frozenset(records.stem(w) for w in """
agreement application appointment booking card certificate checklist confirmation contract copy detail document form guide
idea info information instruction invoice letter list manual note number paper paperwork plan policy receipt
reference reminder renewal scan schedule""".split())


def needs(task: dict) -> dict:
    what = task_about.of(task)
    mail = task_about.mail(what, limit=_READ)
    sure = _sure(what, mail)
    return {
        "people": [{"id": p["id"], "name": p["name"], "phones": _numbers(p)} for p in what.people],
        "organisations": [o for s in what.senders if (o := _organisation(s, mail, what))],
        "emails": _emails(what, mail, sure),
        "files": _files(what, mail, sure),
        "notes": listing.list_by_ids(_notes(what)[:FEW]),
    }


# An event is written about when it's booked, shortly before and just after. The rest of an organisation's mail isn't about it.
_BEFORE, _AFTER = timedelta(days=90), timedelta(days=14)


def of_organisations(what: About, day: date) -> dict:
    """What there is from the organisations an event on `day` names: the emails from around then that say what its title says
    or give its day, the files that came with them, and their numbers. A name on its own can be someone else's, so without
    such an email there is a number only for a name that is hardly ever anything else."""
    mail = task_about.mail(what, (day - _BEFORE).isoformat(), _READ, (day + _AFTER).isoformat())
    bulk, weight, on = _bulk(mail), records.weights(what.words), _says_day(day)
    fits = []
    for e, text in zip(mail, _texts(mail), strict=True):
        body = f"{e.subject}\n{text[:_READ_CHARS]}"
        # A newsletter mentions a great deal, so its subject must say it.
        said = e.subject if e.id in bulk or _TO_MANY.search(text) else body
        if (what.words and share(what.words, said, weight) >= 0.5) or on.search(body):
            fits.append(e)
    known = [s for s in what.senders if any(e.address in s.addresses for e in fits) or task_about.means_only(s)]
    return {
        "organisations": [o for s in known if (o := _organisation(s, task_about.mail(what, limit=_READ), what))],
        "emails": _emails(what, fits, fits) if fits else [],
        "files": _files(what, fits, fits),
    }


MOST_ABOUT_BOOKING = 5


def of_booking(item_id: str, day: date, refused: Collection[str] = ()) -> list[dict]:
    """The email a booking on `day` was found in, then others from the same sender that say the day too, such as a
    reminder of it, newest first and a conversation once. Empty when it was found in something other than an email."""
    with connect() as c:
        own = c.execute("""SELECT g.id, g.thread_id, a.address FROM gmail_messages g
                           LEFT JOIN gmail_addresses a ON a.message_id = g.id AND a.role = 'from'
                           WHERE g.item_id = ?""", (item_id,)).fetchone()
        if not own:
            return []
        rows = c.execute(
            f"""SELECT g.id, g.thread_id, g.sender, g.account, g.sent_at, i.title, substr(untext(i.extracted_text), 1, {_READ_CHARS}) AS text
                FROM gmail_messages g JOIN items i ON i.id = g.item_id
                WHERE i.trashed_at IS NULL AND (g.id = ? OR (g.sent_at >= ? AND g.sent_at < ? AND g.id IN
                    (SELECT message_id FROM gmail_addresses WHERE role = 'from' AND address = ?)))
                ORDER BY g.id != ?, g.sent_at DESC LIMIT {_READ}""",
            (own["id"], (day - _BEFORE).isoformat(), (day + _AFTER).isoformat(), own["address"], own["id"])).fetchall()
    on = _says_day(day)
    fits = {}
    for r in rows:
        if f"mail:{r['thread_id']}" not in refused and (r["id"] == own["id"] or on.search(f"{r['title']}\n{r['text']}")):
            fits.setdefault(r["thread_id"], {"title": r["title"], "from": r["sender"], "at": r["sent_at"],
                                             "link": gmail_index.web_link(r["thread_id"], r["account"])})
    return list(fits.values())[:MOST_ABOUT_BOOKING]


# Many that go to everyone on a list aren't marked as such by their sender.
_TO_MANY = re.compile(r"\bunsubscribe\b|\bopt[ -]out\b|\b(?:view|read|open) (?:this|it)?[^\n]{0,20}\bin (?:your|a|the) browser\b|"
                      r"\bemail preferences\b", re.IGNORECASE)


def _says_day(day: date) -> re.Pattern:
    """Finds a day written out: "12 December", "Dec 12th", "12/12/2026"."""
    name = f"{day:%B}"
    month = f"{name[:3]}(?:{name[3:]})?"
    nth = rf"0?{day.day}(?:st|nd|rd|th)?"
    return re.compile(rf"\b(?:{nth}\s+(?:of\s+)?{month}|{month}\.?\s+{nth}|0?{day.day}[/.]0?{day.month}[/.](?:{day.year}|{day:%y})"
                      rf"|{day.isoformat()})\b", re.IGNORECASE)


# ---------- who to ring ----------


def _numbers(p: dict) -> list[str]:
    return [n for n in (p["phones"] or "").split(", ") if n]


def _organisation(sender: Sender, mail: list[Email], what: About) -> dict | None:
    """An organisation and its number: the one saved in the address book, else the one its emails give most often."""
    name = task_about.together(sender.name)
    if any(task_about.together(p["name"]) == name for p in what.people):
        return None
    saved = next((p for p in contacts.known() if _numbers(p) and task_about.together(p["name"]) == name), None)
    if saved:
        return {"name": sender.name, "phone": _numbers(saved)[0], "email": None}
    oldest = (datetime.now(UTC) - _NUMBER_WITHIN).isoformat(timespec="seconds")
    # Only from an address at its own domain: anyone can call themselves by its name.
    theirs = [e for e in mail if e.address in sender.own and e.sent_at >= oldest]
    said: dict[str, list[tuple[str, Email]]] = {}
    for e, text in zip(theirs, _texts(theirs), strict=True):
        for digits, number in _to_ring(text).items():
            said.setdefault(digits, []).append((number, e))
    if not said:
        return None
    number, email = max(said.values(), key=len)[0]
    return {"name": sender.name, "phone": number, "email": _shown(email)}


def _to_ring(text: str) -> dict[str, str]:
    """The phone numbers a text says to ring, by their digits."""
    out = {}
    for m in _NUMBER.finditer(text):
        digits = re.sub(r"\D", "", m[0])
        if 10 <= len(digits) <= 13 and _TO_RING.search(text[max(0, m.start() - 80):m.start()]):
            out.setdefault(digits, " ".join(m[0].split()))
    return out


def _texts(emails: list[Email]) -> list[str]:
    ids = [e.item_id for e in emails]
    with connect() as c:
        found = dict(c.execute(f"SELECT id, untext(extracted_text) FROM items WHERE id IN ({placeholders(ids)})", ids).fetchall()) if ids else {}
    return [found.get(i) or "" for i in ids]


# ---------- emails ----------


def _sure(what: About, mail: list[Email]) -> list[Email]:
    """The emails that say what the task does: of one or two words, both. A newsletter mentions a great deal, so it must say
    it in its subject."""
    said = [e for e in mail if e.why == "words"]
    bulk = _bulk(said)
    weight = records.weights(what.words)
    fits = {e.id for e, text in zip(said, _texts(said), strict=True)
            if (len(what.words) > 2 and e.id not in bulk)
            or _says(what.words, e.subject if e.id in bulk else f"{e.subject}\n{text[:_READ_CHARS]}", weight)}
    return [e for e in mail if e.why == "thread" or e.id in fits]


def _bulk(mail: list[Email]) -> set[str]:
    """Which of these are newsletters and the like."""
    ids = [e.id for e in mail]
    with connect() as c:
        return {r[0] for r in c.execute(f"SELECT id FROM gmail_messages WHERE automated AND id IN ({placeholders(ids)})", ids)} \
            if ids else set()


def _says(words: list[str], text: str, weight: dict[str, float]) -> bool:
    return not words or share(words, text, weight) >= (1 if len(words) < 3 else _MOST_OF) - 1e-9


def _emails(what: About, mail: list[Email], sure: list[Email]) -> list[dict]:
    """Those that say what the task does; or when none do, the latest with the organisation it names, or with the person
    it is to get in touch with. Newest first, a conversation once."""
    found = sure or [e for e in mail if e.why == "sender" or (e.why == "person" and what.reaching and not what.senders)]
    if not sure and what.words:
        bulk = _bulk(found)
        found = [e for e in found if e.id not in bulk]
    # The conversation it was made from is what it is about, however old.
    found = sorted(found, key=lambda e: e.why != "thread")
    once = list({e.thread_id: e for e in reversed(found)}.values())[::-1]
    if once or what.people or what.senders:
        return [_shown(e) for e in once[:FEW]]
    personal = "i.source = 'gmail' AND EXISTS (SELECT 1 FROM gmail_messages g WHERE g.item_id = i.id AND NOT g.automated)"
    refused = unrelated.ids("mail", what.refused)
    # Enough to still have a few once those that don't belong are left out.
    rows = listing.list_by_ids(_titled(what, personal)[:FEW + len(refused)])
    return [{"title": r["title"], "from": r["email"]["from"], "at": r["created_at"], "link": r["email"]["link"]}
            for r in rows if r["email"] and gmail_index.thread_of(r["email"]["link"]) not in refused][:FEW]


def _shown(e: Email) -> dict:
    with connect() as c:
        row = c.execute("SELECT sender, account FROM gmail_messages WHERE id = ?", (e.id,)).fetchone()
    return {"title": e.subject, "from": row["sender"] or e.address, "at": e.sent_at,
            "link": gmail_index.web_link(e.thread_id, row["account"])}


def _files(what: About, mail: list[Email], sure: list[Email]) -> list[dict]:
    """Documents that came with those emails, or from the organisation: the ones named most like the task, then the
    newest."""
    known = {e.id for e in sure}
    by_id = {e.id: e for e in mail if e.why == "sender" or e.id in known}
    if not by_id:
        return []
    with connect() as c:
        rows = c.execute(f"SELECT message_id, filename, mime FROM gmail_attachments WHERE message_id IN ({placeholders(by_id)}) "
                         "ORDER BY rowid", list(by_id)).fetchall()
    weight = records.weights(what.words)
    docs = [(share(what.words, _as_words(r["filename"]), weight), r) for r in rows
            if gmail_attachments._kind(r["filename"], r["mime"]) in ("pdf", "docx")
            and f"file:{by_id[r['message_id']].thread_id}/{r['filename']}" not in what.refused]
    docs.sort(key=lambda d: by_id[d[1]["message_id"]].sent_at, reverse=True)
    docs.sort(key=lambda d: d[0], reverse=True)
    once = list({r["filename"].lower(): r for _, r in reversed(docs)}.values())[::-1]
    return [{**_shown(by_id[r["message_id"]]), "title": r["filename"]} for r in once[:MOST_FILES]]


def _as_words(name: str) -> str:
    return re.sub(r"[_.-]+", " ", name)


# ---------- notes and files ----------


def _notes(what: About) -> list[str]:
    """The notes and Drive files the task names, then those about an organisation, place or thing in it, then those
    titled like it."""
    with connect() as c:
        named = [r[0] for r in c.execute(f"SELECT id FROM items WHERE id IN ({placeholders(what.items)}) AND source != 'gmail' "
                                         "AND trashed_at IS NULL", what.items)] if what.items else []
    found = dict.fromkeys([*named, *_about(what), *_titled(what, "i.source != 'gmail'")])
    refused = unrelated.ids("item", what.refused)
    return [i for i in found if i not in refused]


def _titled(what: About, where: str) -> list[str]:
    """Items whose titles say what the task does, not just one thing in it: "winter shoes" isn't "shed in winter". Those
    that say most of it first, then the newest."""
    words = what.words
    # What is bought is mostly not something there are notes about.
    if not words or (len(words) == 1 and _BUYING.search(what.text)):
        return []
    weight = records.weights(words)
    match = "title : (" + " OR ".join(f'"{w}"' for w in words) + ")"
    with connect() as c:
        rows = c.execute(f"""SELECT i.id, i.title FROM items_fts f JOIN items i ON i.rowid = f.rowid
                             WHERE items_fts MATCH ? AND {where} AND i.trashed_at IS NULL
                             ORDER BY coalesce(i.edited_at, i.created_at) DESC LIMIT 300""", (match,)).fetchall()
    fits = {r["id"]: share(words, title, weight) for r in rows
            if _says(words, title := _as_words(r["title"]), weight) and (len(words) > 1 or _only(words[0], title))}
    return sorted(fits, key=lambda i: -fits[i])


def _only(word: str, title: str) -> bool:
    """Whether a title is about this one thing. "Garden" is in the names of many places and events."""
    return not {records.stem(w) for w in records.keywords(title)} - {records.stem(word)} - _PLAIN


def _about(what: About) -> list[str]:
    """Notes and files about an organisation, place or thing the task names: it is in the title, or at the top and again
    and again. A statement that only lists a payment to it isn't. One thing in a task of a word or two, like the winter of
    "winter shoes", says too little. In a longer one an everyday word counts when the note has more of the task too, as
    with "morning" and "yoga"."""
    with connect() as c:
        topics = [r[0] for r in c.execute(f"SELECT name FROM entities WHERE id IN ({placeholders(what.topics)})", what.topics)] \
            if len(what.words) > 2 and what.topics else []
    everyday = {t for t in topics if task_about.in_small(t) >= task_about.EVERYDAY} - {s.name for s in what.senders}
    names = {n: w for n in [*(s.name for s in what.senders), *topics] if (w := re.findall(r"\w+", n))}
    if not names:
        return []
    match = " OR ".join(f'"{" ".join(w)}"' for w in names.values())
    # "BritishGas" is British Gas too.
    said = {n: re.compile(rf"\b{r'[\W_]*'.join(map(re.escape, w))}\b", re.IGNORECASE) for n, w in names.items()}
    more = {n: [w for w in what.words if records.stem(w) not in {records.stem(x.lower()) for x in names[n]}]
            for n in everyday & set(names)}
    with connect() as c:
        rows = c.execute("""SELECT i.id, i.title, i.body_text || ' ' || substr(untext(i.extracted_text), 1, 20000) AS text
                             FROM items_fts f JOIN items i ON i.rowid = f.rowid
                             WHERE items_fts MATCH ? AND i.source != 'gmail' AND i.trashed_at IS NULL
                             ORDER BY bm25(items_fts) LIMIT 40""", (match,)).fetchall()
    weight, found = records.weights(what.words), []
    for r in rows:
        title, text = _as_words(r["title"]), r["text"] or ""
        top = f"{title} {text[:_TOP]}"
        if any((name.search(title) or (name.search(text[:_TOP]) and len(name.findall(text)) >= 3))
               and (n not in more or share(more[n], top, {})) for n, name in said.items()):
            found.append((share(what.words, top, weight), r["id"]))
    return [i for _, i in sorted(found, key=lambda f: -f[0])]
