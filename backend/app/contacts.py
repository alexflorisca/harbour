"""The address book: people from Google Contacts, from the user's phones and from their own mail.

Email gives who the user actually writes to and hears from; Google Contacts and the phone (`phone_contacts.py`) give
names, nicknames, companies and phone numbers. All feed the people found in notes: their names help spot people the local model misses, and each
known person is a distinct person with a world of their own (a company, an email domain) that a note saying just
"Dave" can be matched against.
"""

import logging
import re
import sqlite3
import threading
from dataclasses import dataclass
from difflib import SequenceMatcher
from email.utils import getaddresses

from . import google_people, mailboxes, phone_contacts, tenant
from .db import connect, kv_get, new_id, placeholders, transaction
from .importers import gdrive

log = logging.getLogger(__name__)

SCOPE = gdrive.CONTACTS_SCOPE
# People the user has emailed but never saved, which Google keeps as "Other contacts".
OTHER_SCOPE = gdrive.OTHER_CONTACTS_SCOPE
API = "https://people.googleapis.com/v1"
PERSON_FIELDS = google_people.READ

# Addresses that send mail on a machine's behalf: never a person, even when they write often.
AUTOMATED = re.compile(
    r"^(?:no-?reply|do-?not-?reply|donotreply|notifications?|notify|mailer(?:-daemon)?|bounces?|newsletters?|"
    r"news|alerts?|updates?|info|hello|support|team|marketing|billing|accounts?|receipts?|orders?|service)\b",
    re.IGNORECASE)
# Domains shared by everyone, which say nothing about who someone is.
PERSONAL_DOMAINS = {
    "gmail", "googlemail", "hotmail", "outlook", "live", "yahoo", "icloud", "me", "mac", "aol", "btinternet",
    "proton", "protonmail", "msn", "sky", "virginmedia", "talktalk", "mail", "gmx", "fastmail", "hey",
}


def connected() -> bool:
    return SCOPE in gdrive.granted_scopes()


# ---------- addresses on each email ----------


def record_message(c: sqlite3.Connection, message_id: str, headers: dict[str, str]) -> None:
    """Remember who an email was from and to, so mail can be listed by person rather than found by name."""
    c.execute("DELETE FROM gmail_addresses WHERE message_id = ?", (message_id,))
    rows = []
    for role in ("from", "to", "cc"):
        for name, address in getaddresses([headers.get(role, "")]):
            address = address.strip().lower()
            if "@" in address:
                rows.append((message_id, role, address, name.strip().strip('"')[:200]))
    c.executemany("INSERT OR IGNORE INTO gmail_addresses (message_id, role, address, name) VALUES (?, ?, ?, ?)",
                  rows)
    automated = bool(headers.get("list-unsubscribe") or headers.get("list-id")
                     or headers.get("precedence", "").lower() in ("bulk", "list", "junk"))
    c.execute("UPDATE gmail_messages SET automated = ? WHERE id = ?", (int(automated), message_id))


def backfill_addresses() -> int:
    """Fill in addresses for mail indexed before they were kept, from the From and To lines saved with its text."""
    with connect() as c:
        rows = c.execute(
            """SELECT g.id, substr(untext(i.extracted_text), 1, 3000) AS head FROM gmail_messages g
               JOIN items i ON i.id = g.item_id
               WHERE NOT EXISTS (SELECT 1 FROM gmail_addresses a WHERE a.message_id = g.id)""").fetchall()
    done = 0
    for start in range(0, len(rows), 2000):
        with transaction() as c:
            for r in rows[start:start + 2000]:
                head: dict[str, str] = {}
                for line in (r["head"] or "").splitlines()[:3]:
                    if m := re.match(r"(From|To): (.*)", line):
                        head[m[1].lower()] = m[2]
                if head:
                    record_message(c, r["id"], head)
                    done += 1
    return done


# ---------- people from mail ----------


def my_addresses() -> set[str]:
    """The addresses of every account whose mail Harbour reads."""
    found = {(kv_get(gdrive.key("gmail_address", a)) or "").lower() for a in [gdrive.MAIN, *gdrive.account_ids(), *mailboxes.others()]}
    return found - {""}


def _same_name(name: str) -> tuple[str, ...]:
    """A name whichever way round it is written: "Smith, Dave" and "Dave Smith" are the same."""
    return tuple(sorted(re.findall(r"\w+", name.lower())))


class Me:
    """Who the user is, to tell which of the people known is them. They often have a contact of their own, with old
    addresses or none. Made once for each question, as it reads the user's mail."""

    def __init__(self) -> None:
        self.addresses = my_addresses()
        # What most mail from each address is sent under. Other names are left out, as spam likes to pretend it comes
        # from the address it is sent to.
        with connect() as c:
            sent_as = [r["name"] for address in self.addresses for r in c.execute(
                "SELECT name FROM gmail_addresses WHERE role = 'from' AND address = ? AND name != '' "
                "GROUP BY name ORDER BY count(*) DESC, name LIMIT 1", (address,))]
        self._names = {n for name in sent_as if len(n := _same_name(name)) > 1}
        self._firsts = {given.lower() for name in sent_as if (given := _split(name.partition(",")[2] or name)[0])}

    def is_(self, p: dict) -> bool:
        return bool(self.addresses & set(p["emails"])) or bool(
            self._names & {_same_name(p["name"]), _same_name(f"{p['given']} {p['family']}")})

    def called(self, p: dict, text: str) -> bool:
        """Whether a text that seems to call `p` by name means the user, who has the same first name."""
        return p["given"].lower() in self._firsts and not (p["family"] and p["family"].lower() in text.lower())


def rebuild_from_mail() -> int:
    """Count, for every address, the mail the user sent it and the mail it sent the user."""
    me = my_addresses()
    with transaction() as c:
        c.execute("DELETE FROM correspondents")
        if not me:
            return 0
        marks = placeholders(me)
        c.execute(
            f"""INSERT INTO correspondents (address, name, sent, received, last_at, automated)
                SELECT a.address, '', 0, 0, '', 0 FROM gmail_addresses a
                WHERE a.address NOT IN ({marks}) GROUP BY a.address""", list(me))
        c.execute(
            f"""UPDATE correspondents SET sent = x.n, last_at = max(last_at, x.last) FROM (
                    SELECT t.address, count(*) AS n, max(g.sent_at) AS last FROM gmail_addresses t
                    JOIN gmail_addresses f ON f.message_id = t.message_id AND f.role = 'from' AND f.address IN ({marks})
                    JOIN gmail_messages g ON g.id = t.message_id
                    WHERE t.role IN ('to', 'cc') GROUP BY t.address) AS x
                WHERE correspondents.address = x.address""", list(me))
        c.execute(
            """UPDATE correspondents SET received = x.n, last_at = max(last_at, x.last), automated = x.bulk FROM (
                   SELECT f.address, count(*) AS n, max(g.sent_at) AS last, min(g.automated) AS bulk
                   FROM gmail_addresses f JOIN gmail_messages g ON g.id = f.message_id
                   WHERE f.role = 'from' GROUP BY f.address) AS x
               WHERE correspondents.address = x.address""")
        # The name someone goes by most often in the headers.
        c.execute(
            """UPDATE correspondents SET name = x.name FROM (
                   SELECT address, name FROM (
                       SELECT address, name, row_number() OVER (PARTITION BY address ORDER BY count(*) DESC) AS r
                       FROM gmail_addresses WHERE name != '' GROUP BY address, name) WHERE r = 1) AS x
               WHERE correspondents.address = x.address""")
        for r in c.execute("SELECT address FROM correspondents WHERE automated = 0").fetchall():
            if AUTOMATED.match(r[0].split("@")[0]):
                c.execute("UPDATE correspondents SET automated = 1 WHERE address = ?", (r[0],))
        # Nobody the user never wrote to, and nobody automated, counts as a person they know.
        c.execute("DELETE FROM correspondents WHERE sent = 0 AND received < 2")
        n = c.execute("SELECT count(*) FROM correspondents").fetchone()[0]
    forget()
    return n


# ---------- Google Contacts ----------


def _pages(path: str, key: str, **params):
    token = None
    while True:
        page = gdrive.call("GET", API + path, params={**params, **({"pageToken": token} if token else {})},
                           timeout=60).json()
        yield page.get(key) or []
        token = page.get("nextPageToken")
        if not token:
            return


def _first(values: list[dict] | None, field: str) -> str:
    values = values or []
    primary = next((v for v in values if (v.get("metadata") or {}).get("primary")), values[0] if values else {})
    return (primary.get(field) or "").strip()


def _birthday(values: list[dict] | None) -> str:
    """"1990-03-14", or "03-14" for one saved without a year, or "" for none."""
    for v in values or []:
        d = v.get("date") or {}
        if d.get("month") and d.get("day"):
            return (f"{d['year']:04}-" if d.get("year") else "") + f"{d['month']:02}-{d['day']:02}"
    return ""


def _values(p: dict) -> dict:
    """What is kept of someone as Google gives them."""
    org = p.get("organizations") or [{}]
    # Google draws a letter on a coloured circle for someone without a photo, marked as a default.
    own_photos = [f for f in p.get("photos") or [] if not f.get("default")]
    return {
        "name": _first(p.get("names"), "displayName"), "given": _first(p.get("names"), "givenName"),
        "family": _first(p.get("names"), "familyName"),
        "nicknames": ", ".join(n["value"] for n in p.get("nicknames") or [] if n.get("value")),
        "org": (org[0].get("name") or "").strip(), "title": (org[0].get("title") or "").strip(),
        "phones": ", ".join(n["value"] for n in p.get("phoneNumbers") or [] if n.get("value")),
        "emails": ", ".join(sorted({(e.get("value") or "").strip().lower() for e in p.get("emailAddresses") or []} - {""})),
        "photo": _first(own_photos, "url") or None, "birthday": _birthday(p.get("birthdays")),
    }


def sync_google() -> int:
    """Copy the user's Google contacts, and the "Other contacts" Google saved from their mail, and send Google what
    was changed here about the people added in Harbour."""
    if not connected():
        google_people.note_problem(None)
        return 0
    with google_people.lock():
        return _sync_google()


def _sync_google() -> int:
    people = []
    for page in _pages("/people/me/connections", "connections", personFields=PERSON_FIELDS, pageSize=1000):
        people += [("google", p, _values(p)) for p in page]
    if OTHER_SCOPE in gdrive.granted_scopes():
        for page in _pages("/otherContacts", "otherContacts", readMask="names,emailAddresses", pageSize=1000):
            people += [("other", p, _values(p)) for p in page]
    with transaction() as c:
        # Not people added in Harbour, who are brought up to date instead.
        c.execute("DELETE FROM contacts WHERE source IN ('google', 'other')")
        ours = google_people.merge(c, [(p, v) for source, p, v in people if source == "google"])
        for source, p, v in people:
            if (v["name"] or v["emails"]) and p["resourceName"] not in ours:
                c.execute(f"INSERT INTO contacts (id, source, {', '.join(v)}) VALUES (?, ?, {placeholders(v)})",
                          (p["resourceName"], source, *v.values()))
    try:
        google_people.check_missing({p["resourceName"] for source, p, _ in people if source == "google"}, _values)
        google_people.note_problem(google_people.push(_values, after_listing=True))
    finally:
        forget()
    return len(people)


def push_google() -> None:
    """Send Google what was just changed here."""
    with google_people.lock():
        try:
            google_people.note_problem(google_people.push(_values))
        finally:
            forget()


# ---------- everyone known, merged ----------

_cache_lock = threading.Lock()


def _cache() -> dict:
    return tenant.state("contacts", dict)


def forget() -> None:
    with _cache_lock:
        _cache().clear()


def _split(name: str) -> tuple[str, str]:
    words = [w for w in re.sub(r"\(.*?\)", "", name).replace(",", " ").split() if w]
    if len(words) < 2 or not all(w[:1].isupper() for w in words):
        return (words[0] if len(words) == 1 else "", "")
    return words[0], words[-1]


# People kept as they are, each their own entry. Those from a phone are joined to these when they're the same person.
SAVED = ("own", "google")


def known() -> list[dict]:
    """Everyone the user knows, one entry per person: their saved contacts merged with those on their phones and with
    the people they write to. Each has name, given, family, nicknames, org, title, emails, sent and received, and
    `ids`, every contact it was made from."""
    with _cache_lock:
        if (cached := _cache().get("people")) is not None:
            return cached
    with connect() as c:
        mail = {r["address"]: dict(r) for r in c.execute(
            "SELECT address, name, sent, received, last_at FROM correspondents WHERE automated = 0")}
        saved = [_entry(r) for r in c.execute(
            f"SELECT * FROM contacts WHERE source IN ({placeholders(SAVED)})", SAVED)]
        on_phones = [_entry(r) for r in c.execute("SELECT * FROM contacts WHERE source = 'phone' ORDER BY id")]
        other = {e: r["name"] for r in c.execute("SELECT name, emails FROM contacts WHERE source = 'other'")
                 for e in (r["emails"] or "").split(", ") if e}
    people = phone_contacts.join(saved, on_phones)
    claimed = {e for p in people for e in p["emails"]}
    # Someone on the phone with a number and no address, who may turn up in the mail under the same full name.
    unaddressed: dict[str, list[dict]] = {}
    for p in people:
        if p["source"] == "phone" and not p["emails"] and p["given"] and p["family"]:
            unaddressed.setdefault(f"{p['given']} {p['family']}".lower(), []).append(p)
    for address, m in mail.items():
        if address in claimed or not m["sent"]:
            continue
        name = other.get(address) or m["name"] or ""
        given, family = _split(name)
        if family and len(same := unaddressed.get(f"{given} {family}".lower(), [])) == 1:
            same[0]["emails"].append(address)
            continue
        people.append({
            "id": "mail:" + address, "ids": [], "source": "email", "name": name or address, "given": given,
            "family": family, "nicknames": [], "org": "", "title": "", "phones": "", "emails": [address], "photo": None,
            "birthday": "",
        })
    for p in people:
        written = [mail[e] for e in p["emails"] if e in mail]
        p["sent"] = sum(m["sent"] for m in written)
        p["received"] = sum(m["received"] for m in written)
        p["last_at"] = max((m["last_at"] or "" for m in written), default="")
    with _cache_lock:
        _cache()["people"] = people
    return people


def _entry(row: sqlite3.Row) -> dict:
    """A row of the contacts table as someone known."""
    return {
        **{k: row[k] for k in ("id", "source", "name", "given", "family", "org", "title", "phones", "photo", "birthday")},
        "ids": [row["id"]],
        "in_google": row["source"] == "own" and google_people.is_linked(row),
        "nicknames": [n.strip() for n in (row["nicknames"] or "").split(",") if n.strip()],
        "emails": [e for e in (row["emails"] or "").split(", ") if e],
    }


def by_id() -> dict[str, dict]:
    """Known people by the id of every contact they were made from."""
    return {i: p for p in known() for i in p["ids"]}


# What comes before a country's ending where the name goes in front of both: "britishgas.co.uk", "oakfield.sch.uk".
_BEFORE_COUNTRY = frozenset("co com org net ac edu gov govt sch nhs ltd plc me gob gouv go or ne".split())


def domain_label(address: str) -> str | None:
    """The organisation an email address points to, as a bare word: "britishgas" for dave@britishgas.co.uk."""
    *parts, ending = address.rsplit("@", 1)[-1].lower().split(".")
    if len(parts) > 1 and len(ending) == 2 and parts[-1] in _BEFORE_COUNTRY:
        parts.pop()
    label = parts[-1] if parts else ""
    return label if label and label not in PERSONAL_DOMAINS and len(label) >= 3 else None


def by_full_name() -> dict[str, dict]:
    """Known people by their full name, as entities key it: "dave smith"."""
    from .entities import key_for

    out: dict[str, dict] = {}
    for p in known():
        if p["given"] and p["family"]:
            out.setdefault(key_for(f"{p['given']} {p['family']}"), p)
    return out


def by_first_name() -> dict[str, list[dict]]:
    """Known people with both a first and family name, by each name they might be called alone: their first name
    and their nicknames."""
    from .entities import key_for

    out: dict[str, list[dict]] = {}
    for p in known():
        if not (p["given"] and p["family"]):
            continue
        for name in {p["given"], *p["nicknames"]}:
            key = key_for(name)
            if key and " " not in key:
                out.setdefault(key, []).append(p)
    return out


# What can follow a first name with a capital letter and not be their surname.
_NOT_A_SURNAME = frozenset(
    "and or with at in on for to from about the a an re via monday tuesday wednesday thursday friday saturday sunday "
    "today tomorrow tonight january february march april may june july august september october november december".split())
_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")


def by_name_alone() -> dict[str, list[dict]]:
    """Known people by each single name that could mean them when it's all that was said, the one the user is in touch
    with most first. Unlike `by_first_name`, someone saved as just "Mum" is here, and someone known only from mail is
    only when they have what looks like a first name."""
    from .entities import key_for
    from .first_names import FIRST_NAMES

    mine = my_addresses()
    out: dict[str, list[dict]] = {}
    for p in known():
        if set(p["emails"]) & mine:
            continue
        for name in {key_for(n) for n in (p["given"] or p["name"], *p["nicknames"])}:
            if len(name) < 2 or not _WORD.fullmatch(name):
                continue
            if p["source"] != "email" or (p["family"] and name in FIRST_NAMES):
                out.setdefault(name, []).append(p)
    for people in out.values():
        people.sort(key=lambda p: (p["sent"] + p["received"], p["sent"]), reverse=True)
    return out


def by_whole_name() -> dict[str, dict]:
    """Known people by their name as it is shown, which is what follows the @ when one is picked. Of two with the same
    name, it is the one the user is in touch with most."""
    people = known()
    with _cache_lock:
        # Kept with the people it was made from, as it is asked for once for every task that has an @.
        if (cached := _cache().get("whole_names")) is not None and cached[0] is people:
            return cached[1]
    out: dict[str, dict] = {}
    for p in sorted(people, key=_contact, reverse=True):
        for name in (p["name"], f"{p['given']} {p['family']}"):
            if (name := " ".join(name.lower().split())) and "@" not in name:
                out.setdefault(name, p)
    with _cache_lock:
        _cache()["whole_names"] = (people, out)
    return out


def meant_by(name: str, book: dict[str, list[dict]] | None = None) -> dict | None:
    """Who is meant by a first name or nickname alone: whoever has it that the user is in touch with most. None when
    nobody has it, or several do and none of them stands out."""
    from .entities import key_for

    people = (by_name_alone() if book is None else book).get(key_for(name), [])
    if len(people) > 1 and _contact(people[0]) == _contact(people[1]):
        return None
    return people[0] if people else None


def _contact(p: dict) -> tuple[int, int]:
    return p["sent"] + p["received"], p["sent"]


@dataclass(frozen=True)
class Called:
    """Someone a text calls by name, or by a name that sounds like theirs."""
    start: int
    end: int
    #: Who is meant. None when several people have the name and none of them stands out.
    person: dict | None
    #: Everyone with that first name, the one the user is in touch with most first.
    people: list[dict]
    #: Whether the text has their first and family name, as they are written.
    in_full: bool


def _sound(name: str) -> str:
    """A name by its sound, near enough that "Sara" and "Sarah", "Steven" and "Stephen", "Clare" and "Claire" are the same."""
    s = re.sub(r"(.)\1e$", r"\1\1", name.lower()).replace("ph", "f").replace("v", "f")
    s = s[:1] + s[1:].replace("h", "")
    s = re.sub(r"ck|q|x|c(?![eiy])", "k", s).replace("c", "s").replace("z", "s")
    s = re.sub(r"[ae][iy]", "a", s).replace("y", "i")
    return re.sub(r"(.)\1+", r"\1", s)


def names_in(text: str, book: dict[str, list[dict]] | None = None, heard: bool = False) -> list[Called]:
    """Where a short text (a task, an event's title) calls known people by name. A first name alone means whoever
    `meant_by` says, but not when a surname nobody has comes after it: that is someone else. In words that were `heard`,
    a name that nobody has can be one that sounds the same."""
    from .first_names import ALSO_WORDS

    book = by_name_alone() if book is None else book
    sounds: dict[str, str] = {}
    if heard:
        for name in book:
            sounds.setdefault(_sound(name), name)
    words = list(_WORD.finditer(text))
    found = _picked(text)
    picked = [(c.start, c.end) for c in found]
    for i, m in enumerate(words):
        if any(start <= m.start() < end for start, end in picked):
            continue
        tagged = after_at(text, m.start())
        first = m[0].lower()
        if first not in book and m[0][0].isupper():
            first = sounds.get(_sound(first), first)
        if not (people := book.get(first)):
            continue
        beside = i + 1 < len(words) and re.fullmatch(r"\s+", text[m.end():words[i + 1].start()])
        after = words[i + 1][0] if beside else ""
        gap = len(text[m.end():]) - len(rest := text[m.end():].lstrip().lower())
        if p := next((p for p in people if p["family"] and re.match(rf"{re.escape(p['family'].lower())}(?!\w)", rest)), None):
            found.append(Called(m.start(), m.end() + gap + len(p["family"]), p, people, first == m[0].lower()))
            continue
        # "Will" and "Mark" are names only with a capital that isn't the start of the sentence's.
        if first in ALSO_WORDS and not tagged and (not m[0][0].isupper() or not text[:m.start()].strip() or text[:m.start()].rstrip()[-1] in ".!?:"):
            continue
        if after[:1].isupper() and after.lower() not in _NOT_A_SURNAME and after.lower() not in book:
            near = [p for p in people if p["family"] and SequenceMatcher(None, p["family"].lower(), after.lower()).ratio() >= 0.75]
            if heard and near:
                found.append(Called(m.start(), words[i + 1].end(), near[0], people, False))
            continue
        found.append(Called(m.start(), m.end(), meant_by(first, book), people, False))
    return sorted(found, key=lambda c: c.start)


def after_at(text: str, at: int) -> bool:
    """Whether a word has an @ of its own before it, rather than one in an address."""
    before = text[:at - 1][-1:]
    return text[at - 1:at] == "@" and (not before.strip() or before in "([{\"'“‘")


def _picked(text: str) -> list[Called]:
    """The people whose whole name follows an @, as it does once picked from the list: "@Sarah Jones"."""
    found: list[Called] = []
    if "@" not in text:
        return found
    names = by_whole_name()
    longest = max((len(n) for n in names), default=0)
    for at in re.finditer("@", text):
        if not after_at(text, start := at.end()):
            continue
        after = text[start:start + longest].lower()
        for end in range(len(after), 0, -1):
            if (p := names.get(after[:end])) and not text[start + end:start + end + 1].isalnum():
                found.append(Called(start, start + end, p, [p], True))
                break
    return found


def called_in(text: str, book: dict[str, list[dict]] | None = None) -> list[dict]:
    """The known people a short text calls by name, in the order it does."""
    return list({c.person["id"]: c.person for c in names_in(text, book) if c.person}.values())


def contact_for(name: str) -> dict | None:
    from .entities import key_for

    return by_full_name().get(key_for(name))


# ---------- the Contacts page ----------


def everyone(q: str = "", limit: int = 5000) -> list[dict]:
    """Everyone in the address book or written to, once each, A to Z; those known only by an address come last."""
    q = q.strip().lower()
    found = [
        _shown(p)
        for p in known()
        if q in " ".join([p["name"], *p["nicknames"], p["org"] or "", *p["emails"]]).lower()]
    found.sort(key=lambda p: ("@" in p["name"], p["name"].lower()))
    return _with_pages(found[:limit])


SHOWN = ("id", "name", "given", "family", "org", "title", "phones", "emails", "photo", "birthday", "sent", "received")


def _shown(p: dict) -> dict:
    return {**{k: p[k] for k in SHOWN}, "last_at": p["last_at"] or None, "in_google": p.get("in_google", False)}


def person(contact_id: str) -> dict | None:
    """One person as the Contacts page has them: by a contact's id, or as "mail:" and their address, which need not
    be anyone known. None when the contact is gone."""
    address = contact_id.removeprefix("mail:").strip().lower() if contact_id.startswith("mail:") else None
    if address is None:
        found = by_id().get(contact_id)
        if not found:
            # Someone Google saved from mail, who isn't listed by that id.
            with connect() as c:
                row = c.execute("SELECT emails FROM contacts WHERE id = ? AND source = 'other'", (contact_id,)).fetchone()
            address = ((row["emails"] if row else "") or "").split(", ")[0]
    if address is not None:
        if not ADDRESS.fullmatch(address):
            return None
        found = next((p for p in known() if address in p["emails"]), None) or _stranger(address)
    return _with_pages([_shown(found)])[0] if found else None


def _stranger(address: str) -> dict:
    """Someone known only by an address, with the name most often beside it in the mail."""
    with connect() as c:
        row = c.execute("SELECT name FROM gmail_addresses WHERE address = ? AND name != '' "
                        "GROUP BY name ORDER BY count(*) DESC LIMIT 1", (address,)).fetchone()
    name = row["name"] if row else ""
    given, family = _split(name)
    return {"id": "mail:" + address, "name": name or address, "given": given, "family": family, "org": "", "title": "",
            "phones": "", "emails": [address], "photo": None, "birthday": "", "sent": 0, "received": 0, "last_at": None,
            "in_google": False}


# ---------- people added in Harbour ----------


class Taken(Exception):
    """Someone else already has one of these addresses."""


def save_own(name: str, org: str, phones: list[str], emails: list[str], own_id: str | None = None) -> dict | None:
    """Add someone, or change someone added before, here and in Google Contacts where that's allowed. Nobody else in
    Google is written to. None when the one to change is gone."""
    emails = list(dict.fromkeys(e.lower() for e in emails))
    # Nobody is listed twice. Someone known only from mail isn't in the way: this gives them a name.
    for p in known():
        if p["id"] != own_id and p["source"] in SAVED and set(p["emails"]) & set(emails):
            raise Taken(p["name"])
    given, family = _split(name)
    row = (name, given, family, org, ", ".join(dict.fromkeys(phones)), ", ".join(emails))
    with transaction() as c:
        if own_id is None:
            own_id = "own:" + new_id()
            c.execute("INSERT INTO contacts (name, given, family, org, phones, emails, id, source, google_state) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?, 'own', 'new')", (*row, own_id))
        else:
            c.execute("UPDATE contacts SET name = ?, given = ?, family = ?, org = ?, phones = ?, emails = ? "
                      "WHERE id = ? AND source = 'own'", (*row, own_id))
    from . import renames

    forget()
    google_people.queue()
    renames.follow()
    return person(own_id)


def delete_own(own_id: str) -> None:
    google_people.delete(own_id)
    forget()


def restore_own(own_id: str) -> dict | None:
    """Undo deleting someone. None when they are gone."""
    if not google_people.restore(own_id):
        return None
    forget()
    google_people.queue()
    return person(own_id)


# ---------- people a text names ----------

ADDRESS = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"\+?\(?\d[\d\s()-]{7,}\d")
MOST_NAMED = 8


def named_in(text: str) -> list[dict]:
    """The people a text (an answer from Ask) is about, in the order it names them: anyone whose address it gives,
    known or not, and known people it calls by their full name. `said` is their name as the text has it, or None, and
    `reach` is whether the text gives their address or phone number."""
    mine = my_addresses()
    where: dict[str, int] = {}
    found: dict[str, dict] = {}
    said: dict[str, str] = {}

    def add(p: dict, at: int, name: str | None = None) -> None:
        found.setdefault(p["id"], p)
        where[p["id"]] = min(at, where.get(p["id"], at))
        if name:
            said.setdefault(p["id"], name)

    by_address = {e: p for p in known() for e in p["emails"]}
    reached = set()
    for m in ADDRESS.finditer(text):
        address = m[0].lower()
        if address in mine:
            continue
        p = by_address.get(address)
        if not p:
            if AUTOMATED.match(address):
                continue
            p = _stranger(address)
        add(p, m.start())
        reached.add(p["id"])
    numbers = {re.sub(r"\D", "", m[0])[-9:]: m.start() for m in PHONE.finditer(text)}
    for p in known():
        if set(p["emails"]) & mine:
            continue
        for number in (p["phones"] or "").split(", ") if numbers else ():
            digits = re.sub(r"\D", "", number)
            if len(digits) >= 9 and digits[-9:] in numbers:
                add(p, numbers[digits[-9:]])
                reached.add(p["id"])

    lower = text.lower()
    for p in [*found.values(), *known()]:
        if p["id"] in said or set(p["emails"]) & mine:
            continue
        for name in (p["name"], f"{p['given']} {p['family']}"):
            # A first name alone could be anyone's.
            if " " not in name.strip() or name.lower() not in lower:
                continue
            if m := re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE):
                add(p, m.start(), m[0])
                break
    for p in found.values():
        if p["id"] not in said and p["emails"] and (m := _name_like(p["emails"][0], text)):
            add(p, m.start(), m[0])
            if "@" in p["name"]:
                found[p["id"]] = {**p, "name": m[0]}

    ids = sorted(found, key=lambda i: where[i])[:MOST_NAMED]
    rows = _with_pages([_shown(found[i]) for i in ids])
    return [{**r, "said": said.get(r["id"]), "reach": r["id"] in reached} for r in rows]


def _name_like(address: str, text: str) -> re.Match | None:
    """The full name in a text that an address is made from: "Ana Reyes-Holt" for ana.reyes-holt@…"""
    words = [w for w in re.split(r"[^a-z]+", address.split("@")[0].lower()) if w]
    if len(words) < 2 or len(max(words, key=len)) < 3:
        return None
    return re.search(rf"(?<![\w.@]){"[ '’-]".join(words)}(?![\w@])", text, re.IGNORECASE)


def photos() -> dict[str, str]:
    """Contact photos by email address."""
    return {e: p["photo"] for p in known() if p["photo"] for e in p["emails"]}


def _with_pages(rows: list[dict]) -> list[dict]:
    """Adds the page about each person, when notes mention them, matched by full name."""
    from .entities import key_for

    with connect() as c:
        pages = {r["key"]: r["id"] for r in c.execute(
            "SELECT e.key, e.id FROM entities e WHERE e.kind = 'person' AND e.hidden = 0 AND e.key LIKE '% %' "
            "AND EXISTS (SELECT 1 FROM item_entities ie WHERE ie.entity_id = e.id)")}
    for r in rows:
        given, family = r["given"], r["family"]
        if not (given and family):
            given, family = _split(r["name"])
        r["page_id"] = pages.get(key_for(f"{given} {family}")) if given and family else None
    return rows


def status() -> dict:
    with connect() as c:
        return {
            "google": connected(),
            "can_connect": gdrive.configured(),
            # Whether people added here are saved to Google Contacts, and to whose.
            "saves": google_people.can_save(),
            "account": google_people.account(),
            "only_here": c.execute("SELECT count(*) FROM contacts WHERE source = 'own' AND google = ''").fetchone()[0],
            "saved": c.execute("SELECT count(*) FROM contacts WHERE source = 'google'").fetchone()[0],
            "synced_at": kv_get("contacts_synced_at"),
            "phones": phone_contacts.phones(),
        }


def sync() -> None:
    """Refresh everything: addresses on older mail, the people the user writes to, and Google contacts."""
    from datetime import UTC, datetime

    from .db import kv_set

    # Marked done even when it fails, so a failure waits for the next turn instead of redoing the heavy mail
    # rebuild on every scheduler tick.
    try:
        backfill_addresses()
        rebuild_from_mail()
        try:
            sync_google()
        except gdrive.DriveError as e:
            log.warning("contacts: %s", e)
            kv_set("contacts_error", gdrive.plain(str(e)))
    finally:
        kv_set("contacts_synced_at", datetime.now(UTC).isoformat(timespec="seconds"))


def emails_with(addresses: list[str], limit: int = 30) -> list[str]:
    """The items for mail from or to these addresses, newest first."""
    if not addresses:
        return []
    with connect() as c:
        return [r[0] for r in c.execute(
            f"""SELECT g.item_id FROM gmail_addresses a JOIN gmail_messages g ON g.id = a.message_id
                WHERE a.address IN ({placeholders(addresses)}) AND g.item_id IS NOT NULL
                GROUP BY g.item_id ORDER BY max(g.sent_at) DESC LIMIT ?""", (*addresses, limit))]

