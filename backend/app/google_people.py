"""Keeping the people added in Harbour in step with Google Contacts, both ways.

Only people added in Harbour are ever written to: whoever Google had already is read and nothing else. Someone added
here is made once in Google and tied to it by `contacts.google`. `google_base` is what the two last agreed on, so only
what the person changed here since is sent, and everything else Google holds about them stays as it is.

Making someone twice is the thing to avoid, as Google takes the same person as often as they're sent. Each carries a
mark (`clientData`) with their id here. When an answer never came, or a copy of the library was restored, the next
reading of Google's list looks for the mark before anyone is made again.
"""

import json
import logging
import re
import sqlite3
import threading
from datetime import UTC, datetime, timedelta

from . import items, tenant
from .db import connect, kv_set, now, transaction
from .importers import gdrive

log = logging.getLogger(__name__)

API = "https://people.googleapis.com/v1"
MARK = "harbour"
# What can be set about someone here, and so what is compared and sent.
FIELDS = ("name", "org", "phones", "emails")
READ = "names,nicknames,emailAddresses,organizations,phoneNumbers,photos,birthdays,clientData,metadata"
# Undo has this long before someone deleted here is deleted in Google.
UNDO = timedelta(seconds=30)
# Google's list can be some minutes behind what was written to it.
BEHIND = timedelta(minutes=15)
GONE = "own_deleted"


def lock() -> threading.Lock:
    """One change at a time for each person's contacts, as Google asks, and none while its list is being read."""
    return tenant.state("google_people", threading.Lock)


def can_save() -> bool:
    return gdrive.CONTACTS_WRITE_SCOPE in gdrive.granted_scopes(gdrive.MAIN)


def account() -> str:
    """The Google account contacts are in. Someone tied to another one, connected before, is left alone."""
    return gdrive.email_of(gdrive.MAIN).lower()


def is_linked(row: sqlite3.Row | dict) -> bool:
    return bool(row["google"]) and row["google_account"] == account()


def _values(row: sqlite3.Row | dict) -> dict:
    return {k: row[k] for k in FIELDS}


def is_changed(row: sqlite3.Row | dict) -> bool:
    """Whether someone tied to Google was changed here since. Without a base, Google's word is taken."""
    return bool(row["google_base"]) and json.loads(row["google_base"]) != _values(row)


def mark_of(p: dict) -> str:
    return next((d.get("value") or "" for d in p.get("clientData") or [] if d.get("key") == MARK), "")


def _source(p: dict) -> dict:
    return next((s for s in (p.get("metadata") or {}).get("sources") or [] if s.get("type") == "CONTACT"), {})


def _is_older(p: dict, than: str) -> bool:
    """Whether Google's list hasn't caught up with what was last written."""
    at = _source(p).get("updateTime")
    return bool(than and at) and datetime.fromisoformat(at) < datetime.fromisoformat(than)


def take(c: sqlite3.Connection, own_id: str, p: dict, values: dict, seen: dict | None = None) -> None:
    """Make someone here as Google has them. With `seen`, what they were here when Google was asked, a change made
    meanwhile stays and is sent next."""
    row = c.execute("SELECT * FROM contacts WHERE id = ?", (own_id,)).fetchone()
    if not row:
        return
    c.execute("""UPDATE contacts SET google = ?, google_account = ?, google_base = ?, google_at = ?, google_sent = '',
                 google_state = '' WHERE id = ?""",
              (p["resourceName"], account(), json.dumps({k: values[k] for k in FIELDS}),
               _source(p).get("updateTime") or "", own_id))
    if seen is None or _values(row) == seen:
        c.execute(f"UPDATE contacts SET {', '.join(f'{k} = ?' for k in values)} WHERE id = ?", (*values.values(), own_id))


# ---------- reading ----------


def merge(c: sqlite3.Connection, people: list[tuple[dict, dict]]) -> set[str]:
    """Take in Google's list, each as Google gives them and as a row here. Returns the ids Google has for people
    added here, or being deleted, who aren't to be listed a second time."""
    rows = {r["id"]: r for r in c.execute("SELECT * FROM contacts WHERE source IN ('own', ?)", (GONE,))}
    tied = {r["google"]: r["id"] for r in rows.values() if is_linked(r)}
    ours = set()
    for p, values in people:
        own_id = tied.get(p["resourceName"])
        if not own_id:
            marked = rows.get(mark_of(p))
            if not marked or marked["google"]:
                continue
            own_id = marked["id"]
        row = rows[own_id]
        ours.add(p["resourceName"])
        if row["source"] == GONE:
            if not row["google"]:
                c.execute("UPDATE contacts SET google = ?, google_account = ? WHERE id = ?", (p["resourceName"], account(), own_id))
        elif not row["google"]:
            # Made here, but the answer never came, or this is an older copy of the library: only now is it known.
            take(c, own_id, p, values, seen={} if row["google_state"] == "sending" else None)
        elif not is_changed(row) and not _is_older(p, row["google_at"]):
            take(c, own_id, p, values)
    return ours


def check_missing(listed: set[str], read) -> None:
    """Someone added here who isn't in Google's list was deleted there, or goes by another id now. Google is asked
    about each before they go from here too. `read` makes a row of what Google gives."""
    with connect() as c:
        rows = [r for r in c.execute("SELECT * FROM contacts WHERE source = 'own'") if is_linked(r) and r["google"] not in listed]
    for row in rows:
        try:
            p = _get(row["google"])
        except gdrive.DriveError as e:
            if "API 404" not in str(e):
                log.warning("contacts: couldn't ask Google about someone: %s", e)
                continue
            with transaction() as c:
                if is_changed(row):
                    # Changed here after they were deleted there: what the person wrote isn't thrown away.
                    _untie(c, row["id"])
                else:
                    c.execute("DELETE FROM contacts WHERE id = ? AND source = 'own'", (row["id"],))
            continue
        with transaction() as c:
            c.execute("DELETE FROM contacts WHERE id = ? AND source = 'google'", (p["resourceName"],))
            if is_changed(row):
                c.execute("UPDATE contacts SET google = ? WHERE id = ?", (p["resourceName"], row["id"]))
            else:
                take(c, row["id"], p, read(p), seen=_values(row))


def _untie(c: sqlite3.Connection, own_id: str) -> None:
    c.execute("""UPDATE contacts SET google = '', google_account = '', google_base = '', google_at = '', google_sent = '',
                 google_state = '' WHERE id = ?""", (own_id,))


def _get(resource: str) -> dict:
    return gdrive.call("GET", f"{API}/{resource}", timeout=60,
                       params={"personFields": READ, "sources": "READ_SOURCE_TYPE_CONTACT"}).json()


# ---------- writing ----------


def _name(name: str) -> dict:
    words = name.split()
    return {"givenName": " ".join(words[:-1]), "familyName": words[-1]} if len(words) > 1 else {"givenName": name}


def _several(text: str) -> list[str]:
    return [v for v in text.split(", ") if v]


def _same_as(value: str) -> str:
    """A number however it's spaced, or an address however it's capitalised."""
    return value.lower() if "@" in value else re.sub(r"[^\d+]", "", value) or value


def _with_changes(have: list[dict], was: str, wanted: str) -> list[dict]:
    """Google's numbers or addresses with the ones taken out here gone, the new ones added and any spaced differently
    now written that way. The rest keep their labels, and ones Google has that were never here stay."""
    before, after = ({_same_as(v): v for v in _several(text)} for text in (was, wanted))
    kept = []
    for e in have:
        key = _same_as(e.get("value") or "")
        if key in before and key not in after:
            continue
        kept.append({**e, "value": after[key]} if key in after and after[key] != before.get(key) else e)
    there = {_same_as(e.get("value") or "") for e in kept}
    return kept + [{"value": v} for k, v in after.items() if k not in there and k not in before]


def _create(row: sqlite3.Row) -> dict:
    body = {"names": [_name(row["name"])], "clientData": [{"key": MARK, "value": row["id"]}],
            "phoneNumbers": [{"value": v} for v in _several(row["phones"])],
            "emailAddresses": [{"value": v} for v in _several(row["emails"])],
            "organizations": [{"name": row["org"]}] if row["org"] else []}
    return gdrive.call("POST", f"{API}/people:createContact", params={"personFields": READ}, timeout=60,
                       json={k: v for k, v in body.items() if v}).json()


def _update(row: sqlite3.Row) -> dict:
    """Send what changed here since the two agreed, and nothing else."""
    was, wanted = json.loads(row["google_base"]), _values(row)
    for attempt in (1, 2):
        p = _get(row["google"])
        body: dict = {}
        if wanted["name"] != was["name"]:
            body["names"] = [_name(wanted["name"])]
        if wanted["org"] != was["org"]:
            orgs = p.get("organizations") or []
            body["organizations"] = ([{**(orgs[0] if orgs else {}), "name": wanted["org"]}] if wanted["org"] else []) + orgs[1:]
        for field, key in (("phones", "phoneNumbers"), ("emails", "emailAddresses")):
            if wanted[field] != was[field]:
                body[key] = _with_changes(p.get(key) or [], was[field], wanted[field])
        try:
            return gdrive.call(
                "PATCH", f"{API}/{row['google']}:updateContact", timeout=60,
                params={"updatePersonFields": ",".join(body), "personFields": READ},
                json={"etag": p.get("etag"), "metadata": {"sources": [_source(p)]}, **body}).json()
        except gdrive.DriveError as e:
            # Changed in Google between the reading and the writing: once more, from what it is now.
            if attempt == 2 or "API 400" not in str(e) or "etag" not in str(e).lower():
                raise
    raise AssertionError("unreachable")


def _who(row: sqlite3.Row) -> set[str]:
    """What makes someone the same person as one Google has: an address, or their name with a number."""
    return {*_several(row["emails"]), *(f"{row['name'].lower()} {_same_as(n)}" for n in _several(row["phones"]))}


def _next(after_listing: bool, tried: set[str]) -> sqlite3.Row | None:
    """The next person to make, change or delete in Google."""
    undo_until = (datetime.now(UTC) - UNDO).isoformat(timespec="seconds")
    behind = (datetime.now(UTC) - BEHIND).isoformat(timespec="seconds")
    with connect() as c:
        in_google = {w for r in c.execute("SELECT name, phones, emails FROM contacts WHERE source = 'google'") for w in _who(r)}
        for r in c.execute("SELECT * FROM contacts WHERE source IN ('own', ?) ORDER BY rowid", (GONE,)):
            if f"{r['id']} {_values(r)} {r['source']}" in tried:
                continue
            if r["source"] == GONE:
                if r["google_sent"] <= undo_until and (is_linked(r) or (after_listing and r["google_sent"] <= behind)):
                    return r
            elif is_linked(r):
                if is_changed(r):
                    return r
            elif not r["google"] and not in_google & _who(r):
                # Just added; or it's known from Google's list that they aren't there.
                if r["google_state"] == "new" or (after_listing and (r["google_state"] != "sending" or r["google_sent"] <= behind)):
                    return r
    return None


def push(read, after_listing: bool = False) -> str | None:
    """Send Google whatever changed here. Returns what went wrong with it, in words, if anything Google refused.
    Raises when it couldn't be reached, to be tried again. Call it holding `lock`."""
    if not can_save():
        return None
    problem = None
    tried: set[str] = set()
    while row := _next(after_listing, tried):
        tried.add(f"{row['id']} {_values(row)} {row['source']}")
        try:
            _send(row, read)
        except gdrive.DriveError as e:
            if gdrive.passing(str(e)):
                raise
            log.warning("contacts: Google refused a change: %s", e)
            problem = f"Couldn’t save {row['name']} to Google Contacts. {gdrive.explain(str(e), 'Google Contacts')['text']}"
    return problem


def _send(row: sqlite3.Row, read) -> None:
    if row["source"] == GONE:
        if row["google"]:
            try:
                gdrive.call("DELETE", f"{API}/{row['google']}:deleteContact", timeout=60)
            except gdrive.DriveError as e:
                if "API 404" not in str(e):
                    raise
        with transaction() as c:
            c.execute("DELETE FROM contacts WHERE id = ? AND source = ?", (row["id"], GONE))
        return
    if row["google"]:
        try:
            p = _update(row)
        except gdrive.DriveError as e:
            if "API 404" not in str(e):
                raise
            # Deleted there while they were changed here: made again once Google's list has been read.
            with transaction() as c:
                _untie(c, row["id"])
            return
    else:
        with transaction() as c:
            c.execute("UPDATE contacts SET google_state = 'sending', google_sent = ? WHERE id = ?", (now(), row["id"]))
        try:
            p = _create(row)
        except gdrive.DriveError as e:
            # A refusal is certain: they weren't made. After anything else they may have been.
            if re.search(r"API 4\d\d", str(e)) or isinstance(e, gdrive.NotConnected):
                with transaction() as c:
                    c.execute("UPDATE contacts SET google_state = 'new' WHERE id = ?", (row["id"],))
            raise
    with transaction() as c:
        take(c, row["id"], p, read(p), seen=_values(row))


# ---------- what the person does ----------


def queue(wait: timedelta = timedelta()) -> None:
    if not can_save():
        return
    with transaction() as c:
        items.enqueue(c, "contacts_push")
        if wait:
            c.execute("UPDATE jobs SET run_after = ? WHERE id = last_insert_rowid()",
                      ((datetime.now(UTC) + wait).isoformat(timespec="seconds"),))


class CannotDelete(Exception):
    """They're in Google Contacts, where Harbour may not delete them."""


def delete(own_id: str) -> None:
    """Take someone added here away, from Google too once there has been time to undo it."""
    with transaction() as c:
        row = c.execute("SELECT * FROM contacts WHERE id = ? AND source = 'own'", (own_id,)).fetchone()
        if not row:
            return
        linked = is_linked(row)
        if linked and not can_save():
            raise CannotDelete
        if linked or row["google_state"] == "sending":
            c.execute("UPDATE contacts SET source = ?, google_sent = ? WHERE id = ?", (GONE, now(), own_id))
        else:
            c.execute("DELETE FROM contacts WHERE id = ?", (own_id,))
    if linked:
        queue(UNDO + timedelta(seconds=2))


def restore(own_id: str) -> bool:
    """Bring back someone just deleted. False when they are gone for good."""
    with transaction() as c:
        return c.execute("UPDATE contacts SET source = 'own', google_sent = '' WHERE id = ? AND source = ?",
                         (own_id, GONE)).rowcount > 0


def forget_unsent(c: sqlite3.Connection) -> None:
    """For a copy of the library: nothing that was on its way to Google is sent again from it."""
    c.execute("DELETE FROM jobs WHERE type = 'contacts_push'")
    c.execute("DELETE FROM contacts WHERE source = ?", (GONE,))
    c.execute("UPDATE contacts SET google_base = '', google_at = '', google_state = '', google_sent = '' WHERE source = 'own'")


def note_problem(problem: str | None) -> None:
    kv_set("contacts_error", problem)
