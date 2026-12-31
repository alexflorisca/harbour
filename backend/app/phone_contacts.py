"""The contacts on the user's phones, as the Android app sends them.

Only a copy comes here, once the person asks for it on that phone, and the app sends it again when something in it
changes. Nothing is ever written back to a phone. Most people on a phone are in Google Contacts as well, so the two
are joined into one entry each, erring towards showing someone twice over mixing two people up.
"""

import json
import re
import sqlite3
from datetime import UTC, datetime

from . import contacts
from .db import connect, transaction

# Which phones are shown: {device: {name, version, at}}.
PHONES = "phone_contacts"
LONGEST = 200


def _shown(c: sqlite3.Connection) -> dict[str, dict]:
    row = c.execute("SELECT value FROM kv WHERE key = ?", (PHONES,)).fetchone()
    return json.loads(row["value"]) if row else {}


def _set_shown(c: sqlite3.Connection, shown: dict[str, dict]) -> None:
    c.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
              (PHONES, json.dumps(shown)))


def _rows(device: str) -> tuple[str, tuple]:
    """The rows of one phone, as a condition."""
    prefix = f"phone:{device}:"
    return "source = 'phone' AND substr(id, 1, ?) = ?", (len(prefix), prefix)


def phones() -> list[dict]:
    """The phones whose contacts are shown, with how many each has. `version` is the app's own mark for what it sent."""
    out = []
    with connect() as c:
        for device, p in _shown(c).items():
            where, params = _rows(device)
            count = c.execute(f"SELECT count(*) FROM contacts WHERE {where}", params).fetchone()[0]
            out.append({"device": device, **p, "count": count})
    return out


def save(device: str, name: str, version: str, people: list[dict], asked: bool) -> bool:
    """Replace what is kept of one phone. False, and nothing kept, when the person hasn't asked for this phone's
    contacts or has since turned them off, perhaps from another device while this one was sending."""
    rows = {}
    for p in people:
        # Joined with ", " in the table. What follows a comma in a number is dialled once the call is answered.
        numbers = _each(re.split(r"[,;]", n)[0] for n in p["phones"])
        emails = _each(e.lower() for e in p["emails"] if "@" in e and "," not in e)
        full = _line(p["name"])
        if not full and not emails and not numbers:
            continue
        rows[f"phone:{device}:{p['id'][:LONGEST]}"] = (
            "phone", full or (emails or numbers)[0], _line(p["given"]), _line(p["family"]), _line(p["nickname"]), _line(p["org"]),
            _line(p["title"]), ", ".join(numbers), ", ".join(emails))
    where, params = _rows(device)
    with transaction() as c:
        shown = _shown(c)
        if device not in shown and not asked:
            return False
        c.execute(f"DELETE FROM contacts WHERE {where}", params)
        c.executemany(
            """INSERT INTO contacts (id, source, name, given, family, nicknames, org, title, phones, emails)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", [(i, *r) for i, r in rows.items()])
        shown[device] = {"name": _line(name) or "Phone", "version": version,
                         "at": datetime.now(UTC).isoformat(timespec="seconds")}
        _set_shown(c, shown)
    contacts.forget()
    return True


def remove(device: str) -> None:
    where, params = _rows(device)
    with transaction() as c:
        c.execute(f"DELETE FROM contacts WHERE {where}", params)
        shown = _shown(c)
        shown.pop(device, None)
        _set_shown(c, shown)
    contacts.forget()


def _line(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()[:LONGEST]


def _each(values) -> list[str]:
    return list(dict.fromkeys(v for v in map(_line, values) if v))


# ---------- joining ----------


def _digits(number: str) -> str:
    """How numbers are matched: +44 7400 123456 and 07400 123456 are the same."""
    return re.sub(r"\D", "", number)[-9:]


def _numbers(p: dict) -> list[str]:
    """Someone's numbers to match by. Short ones, like a voicemail's, are anyone's."""
    return [d for n in (p["phones"] or "").split(", ") if len(d := _digits(n)) >= 7]


def _words(p: dict) -> frozenset[str]:
    return frozenset(re.findall(r"\w+", p["name"].lower()))


def _alike(p: dict, q: dict) -> bool:
    """Whether two names could be one person's: "Dave" and "Dave Smith", or either without a name of its own."""
    a, b = _words(p), _words(q)
    return a <= b or b <= a or "@" in p["name"] or "@" in q["name"]


def join(saved: list[dict], on_phones: list[dict]) -> list[dict]:
    """Saved people and those on the phones, one entry each. Two are the same person when they share an email address
    or a number and their names are alike (a couple with one landline stay two), or have the same full name and at most
    one of them has a number."""
    people: list[dict] = []
    by_reach: dict[str, list[dict]] = {}
    by_name: dict[frozenset[str], list[dict]] = {}

    def index(p: dict) -> None:
        for key in [*p["emails"], *_numbers(p)]:
            at = by_reach.setdefault(key, [])
            if not any(q is p for q in at):
                at.append(p)

    def add(p: dict) -> None:
        people.append(p)
        by_name.setdefault(_words(p), []).append(p)
        index(p)

    def same(p: dict) -> dict | None:
        numbers = _numbers(p)
        for key in [*p["emails"], *numbers]:
            for q in by_reach.get(key, []):
                if _alike(p, q):
                    return q
        words = _words(p)
        named = by_name.get(words, []) if len(words) > 1 else []
        return named[0] if len(named) == 1 and not (numbers and _numbers(named[0])) else None

    for p in saved:
        add(p)
    for p in on_phones:
        if not (q := same(p)):
            add(p)
            continue
        q["ids"] += p["ids"]
        for k in ("emails", "nicknames"):
            q[k] += [v for v in p[k] if v not in q[k]]
        numbers = [n for n in (q["phones"] or "").split(", ") if n]
        had = {_digits(n) for n in numbers}
        q["phones"] = ", ".join([*numbers, *(n for n in p["phones"].split(", ") if n and _digits(n) not in had)])
        for k in ("org", "title"):
            q[k] = q[k] or p[k]
        index(q)
    return people
