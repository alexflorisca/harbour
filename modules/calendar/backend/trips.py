"""Trips: the days away, with everything booked for them on one page.

A trip is found from bookings: the reminders that confirmation emails leave, and the events Google Calendar has for
flights, trains and stays. It takes a night away to be one, so a day return or a table for two never is. Someone can
also add their own. A trip keeps only its name, its days, and the notes put with it. What happens on it is read from
the calendar each time, so a booking that moves or is cancelled is right on the page too.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, timedelta

from app import gmail_index, place_names, reminders
from app.db import connect, new_id, now, placeholders, transaction
from app.export import Files, Part, table
from app.portable import Kept
from app.gmail_attachments import NOT_DOCUMENTS
from app.records import like

from . import calendar, places

SCHEMA = """
-- Days away. `last` is the last day. `named` and `dated`: the person chose the name or the days, so bookings no longer
-- change them. `found`: made from bookings rather than added. `removed`: taken away, and kept so it isn't found again.
CREATE TABLE IF NOT EXISTS calendar_trips (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    first TEXT NOT NULL,
    last TEXT NOT NULL,
    named INTEGER NOT NULL DEFAULT 0,
    dated INTEGER NOT NULL DEFAULT 0,
    found INTEGER NOT NULL DEFAULT 0,
    removed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS calendar_trips_last ON calendar_trips(last);
-- Notes and files someone put with a trip.
CREATE TABLE IF NOT EXISTS calendar_trip_items (
    trip_id TEXT NOT NULL REFERENCES calendar_trips(id) ON DELETE CASCADE,
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    added_at TEXT NOT NULL,
    PRIMARY KEY (trip_id, item_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS calendar_trip_items_item ON calendar_trip_items(item_id);
-- Things on those days that have nothing to do with the trip.
CREATE TABLE IF NOT EXISTS calendar_trip_left_out (
    trip_id TEXT NOT NULL REFERENCES calendar_trips(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    PRIMARY KEY (trip_id, key)
) WITHOUT ROWID;
"""

MOST_DAYS = calendar.MAX_DAYS
# A trip under way began up to this long ago.
LOOK_BACK = 60
# The way out and the way back, booked apart, are one trip when they are no further apart than this.
LONGEST_BETWEEN = 21
TEXT_READ = 4000


# ---------- finding trips in bookings ----------


@dataclass(frozen=True)
class Leg:
    """One booking: a journey, a stay or a hired car, from `first` to `last`."""
    kind: str
    first: date
    last: date
    origin: str = ""
    to: str = ""
    name: str = ""

    @property
    def travels(self) -> bool:
        return self.kind in ("Flight", "Train")


BOOKED = re.compile(r"^(Flight|Train|Hotel|Car hire)(?: ([A-Z0-9]{3,8}))?(?: with |: | back: )|^(Check out|Return the car): ")
KIND_OF = {"Check out": "Hotel", "Return the car": "Car hire"}
EVENT = re.compile(r"^(Flight|Train|Stay|Hotel|Car hire|Car rental)\b(?:\s+(?:to|at|in|with)\b|:)", re.IGNORECASE)
EVENT_KIND = {"stay": "Hotel", "car rental": "Car hire"}


def _emailed(c, since: date) -> list[Leg]:
    """Bookings from confirmation emails. One email can leave two reminders: the way out and back, or in and out."""
    rows = c.execute(
        """SELECT r.item_id, r.due, r.text, i.title FROM reminders r
           JOIN items i ON i.id = r.item_id WHERE i.trashed_at IS NULL AND i.source = 'gmail' AND r.due >= ?
           ORDER BY r.due""", (since.isoformat(),)).fetchall()
    by_email: dict[tuple[str, str], list] = {}
    for r in rows:
        if m := BOOKED.match(r["text"]):
            by_email.setdefault((r["item_id"], m[1] or KIND_OF[m[3]]), []).append(r)
    legs = []
    for (item_id, kind), found in by_email.items():
        text = c.execute("SELECT substr(untext(extracted_text), 1, ?) FROM items WHERE id = ?", (TEXT_READ, item_id)).fetchone()[0]
        origin, to = places.journey(found[0]["title"], text or "") if kind in ("Flight", "Train") else ("", "")
        town, name = places.stay(found[0]["title"], text or "") if kind == "Hotel" else ("", "")
        days = [date.fromisoformat(r["due"]) for r in found]
        legs.append(Leg(kind, min(days), max(days), origin, to or town, name))
    return legs


def _in_calendar(c, since: date) -> list[Leg]:
    """Journeys and stays among the calendar's events, which Gmail adds as "Flight to Lisbon (TP 1363)"."""
    legs = []
    for e in c.execute("SELECT title, location, start, end, all_day FROM calendar_events WHERE start >= ?", (since.isoformat(),)):
        m = EVENT.match(e["title"])
        if not m:
            continue
        kind = EVENT_KIND.get(m[1].lower(), m[1].capitalize())
        first = date.fromisoformat(e["start"][:10])
        last = date.fromisoformat((e["end"] or e["start"])[:10])
        if e["all_day"] and last > first:
            # Google's all-day end is the day after. A stay's last night is slept, and left the next morning.
            last -= timedelta(days=0 if kind == "Hotel" else 1)
        if kind in ("Flight", "Train"):
            origin, to = places.journey(e["title"])
            legs.append(Leg(kind, first, first, origin or places.tidy(e["location"] or ""), to))
        else:
            town, name = places.stay(e["title"]) if kind == "Hotel" else ("", "")
            legs.append(Leg(kind, first, last, "", town, name))
    return legs


def _without_repeats(journeys: list[Leg]) -> list[Leg]:
    """The same journey from its email and from the calendar is one, with what each of them knows."""
    kept: list[Leg] = []
    for a in journeys:
        n = next((n for n, b in enumerate(kept) if b.kind == a.kind and b.first == a.first
                  and (not a.to or not b.to or places.same(a.to, b.to))), None)
        if n is None:
            kept.append(a)
        else:
            b = kept[n]
            kept[n] = replace(b, last=max(a.last, b.last), origin=b.origin or a.origin, to=b.to or a.to)
    return kept


def _there_and_back(journeys: list[Leg]) -> list[tuple[date, date]]:
    """The days between journeys booked one way at a time: out, perhaps on somewhere else, and home."""
    spans, n = [], 0
    while n < len(journeys):
        out, at = journeys[n], n
        while at + 1 < len(journeys):
            here, then = journeys[at], journeys[at + 1]
            if (then.first - here.first).days > LONGEST_BETWEEN or not here.to or not then.to or places.same(here.to, then.to) \
                    or (then.origin and not places.same(then.origin, here.to)):
                break
            at += 1
            # Home again. When it isn't known where home is, the second journey is taken to be the way back.
            if not out.origin or places.same(then.to, out.origin):
                break
        if at > n and journeys[at].first > out.first:
            spans.append((out.first, journeys[at].first))
        n = at + 1
    return spans


def _touching(spans: Iterable[tuple[date, date]]) -> list[tuple[date, date]]:
    """Spans that share a day, joined."""
    out: list[tuple[date, date]] = []
    for first, last in sorted(spans):
        if out and first <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], last))
        else:
            out.append((first, last))
    return out


def _place(legs: list[Leg]) -> str:
    """What to call the trip: where the longest of it is spent, or else the name of the place stayed at."""
    journeys = [leg for leg in legs if leg.travels]
    home = journeys[0].origin if journeys else ""
    best, longest = "", -1
    for n, leg in enumerate(journeys):
        until = leg.last if leg.last > leg.first else journeys[n + 1].first if n + 1 < len(journeys) else leg.first
        if leg.to and not (home and places.same(leg.to, home)) and (until - leg.first).days > longest:
            best, longest = leg.to, (until - leg.first).days
    stays = sorted((leg for leg in legs if leg.kind == "Hotel"), key=lambda s: s.first - s.last)
    return best or next((s.to for s in stays if s.to), "") or next((s.name for s in stays if s.name), "") or "Trip"


def find(legs: list[Leg]) -> list[tuple[date, date, str]]:
    """The trips in a list of bookings: first day, last day and name."""
    legs = sorted(legs, key=lambda leg: (leg.first, -(leg.last - leg.first).days))
    journeys = _without_repeats([leg for leg in legs if leg.travels])
    others = [leg for leg in legs if not leg.travels]
    nights = _touching((leg.first, leg.last) for leg in [*journeys, *others] if leg.last > leg.first and leg.kind != "Car hire")

    def near(leg: Leg, span: tuple[date, date], by: int) -> bool:
        return leg.first <= span[1] + timedelta(days=by) and leg.last >= span[0] - timedelta(days=by)

    alone = [j for j in journeys if not any(near(j, s, 1) for s in nights)]
    spans = _touching([*nights, *_there_and_back(alone)])
    trips = []
    for n, span in enumerate(spans):
        # A flight the day before the hotel, or home the day after, is part of it; one between two trips is only in one.
        mine = [leg for leg in [*journeys, *others] if near(leg, span, 0)
                or (near(leg, span, 1) and not any(near(leg, s, 0) for s in spans))]
        first = min([span[0], *(leg.first for leg in mine)])
        last = max([span[1], *(leg.last for leg in mine)])
        if n and trips and first <= trips[-1][1]:
            first = max(span[0], trips[-1][1])
        trips.append((first, last, _place(sorted(mine, key=lambda leg: leg.first))))
    return [t for t in trips if (t[1] - t[0]).days < MOST_DAYS]


def refresh(today: date | None = None) -> bool:
    """Bring trips in step with the bookings: new ones appear, ones whose bookings moved move, and ones with nothing
    booked any more go, unless the person has made them their own."""
    today = today or date.today()
    since = today - timedelta(days=LOOK_BACK)
    with connect() as c:
        found = [t for t in find([*_emailed(c, since), *_in_calendar(c, since)]) if t[1] >= today]
        rows = [dict(r) for r in c.execute(
            """SELECT t.*, EXISTS (SELECT 1 FROM calendar_trip_items WHERE trip_id = t.id) AS has_notes
               FROM calendar_trips t WHERE last >= ? AND (removed = 0 OR found = 1) ORDER BY removed, found, first""",
            (since.isoformat(),))]
    changes: list[tuple[str, tuple]] = []
    matched: set[str] = set()

    def keep(row: dict, first: date, last: date, title: str) -> None:
        matched.add(row["id"])
        if row["removed"] or not row["found"]:
            return
        to = (row["title"] if row["named"] or title == "Trip" else title,
              *((row["first"], row["last"]) if row["dated"] else (first.isoformat(), last.isoformat())))
        if to != (row["title"], row["first"], row["last"]):
            changes.append(("UPDATE calendar_trips SET title = ?, first = ?, last = ? WHERE id = ?", (*to, row["id"])))

    left = []
    for first, last, title in found:
        row = next((r for r in rows if r["id"] not in matched and r["first"] <= last.isoformat() and r["last"] >= first.isoformat()), None)
        if row:
            keep(row, first, last, title)
        else:
            left.append((first, last, title))
    for first, last, title in left:
        # The whole trip moved to other days: it keeps its notes.
        row = next((r for r in rows if r["id"] not in matched and r["found"] and not r["removed"] and not r["dated"]
                    and r["last"] >= today.isoformat() and r["title"] == title != "Trip"), None)
        if row:
            keep(row, first, last, title)
        else:
            changes.append(("INSERT INTO calendar_trips (id, title, first, last, found, created_at) VALUES (?, ?, ?, ?, 1, ?)",
                            (new_id(), title, first.isoformat(), last.isoformat(), now())))
    for r in rows:
        if r["id"] not in matched and r["found"] and not r["removed"] and r["last"] >= today.isoformat() \
                and not (r["named"] or r["dated"] or r["has_notes"]):
            changes.append(("DELETE FROM calendar_trips WHERE id = ?", (r["id"],)))
    if changes:
        with transaction() as c:
            for sql, params in changes:
                c.execute(sql, params)
    return bool(changes)


def tick() -> bool:
    refresh()
    return False


# ---------- a trip's page ----------


class Missing(LookupError):
    pass


def _summary(r) -> dict:
    return {"id": r["id"], "title": r["title"], "first": r["first"], "last": r["last"]}


def between(c, first: str, last: str) -> list[dict]:
    """Trips with a day from `first` to `last`, both included."""
    return [_summary(r) for r in c.execute(
        "SELECT * FROM calendar_trips WHERE removed = 0 AND first <= ? AND last >= ? ORDER BY first, last", (last, first))]


def everything() -> list[dict]:
    with connect() as c:
        return [_summary(r) for r in c.execute("SELECT * FROM calendar_trips WHERE removed = 0 ORDER BY first, last")]


def _row(c, trip_id: str):
    row = c.execute("SELECT * FROM calendar_trips WHERE id = ? AND removed = 0", (trip_id,)).fetchone()
    if not row:
        raise Missing(trip_id)
    return row


FLIGHT_NUMBER = re.compile(r"\b([A-Z][A-Z0-9]|[0-9][A-Z])\s?(\d{2,4})\b")
REF = re.compile(r"^ref (\S+)$")
KINDS = [
    ("flight", re.compile(r"^flight\b", re.IGNORECASE)), ("train", re.compile(r"^train\b", re.IGNORECASE)),
    ("stay", re.compile(r"^(?:hotel|stay|check[- ]?(?:in|out))\b", re.IGNORECASE)),
    ("car", re.compile(r"^(?:car (?:hire|rental)|return the car)\b", re.IGNORECASE)),
    ("table", re.compile(r"^table\b", re.IGNORECASE)), ("tickets", re.compile(r"^tickets?\b", re.IGNORECASE)),
]


def kind_of(title: str) -> str:
    return next((kind for kind, rx in KINDS if rx.search(title)), "event")


def _number(text: str) -> str:
    m = FLIGHT_NUMBER.search(text)
    return f"{m[1]}{m[2]}" if m else ""


def _worded(text: str, subject: str, body: str) -> str:
    """A booking's reminder said as the traveller would: "Flight to Lisbon" for "Flight TP1363: Booking confirmed"."""
    head = text.split(" · ")[0]
    kind = kind_of(head)
    if kind in ("flight", "train"):
        origin, to = places.journey(subject, body)
        where = origin if " back: " in head else to
        return f"{kind.capitalize()} to {where}" if where else f"{kind.capitalize()} back" if " back: " in head else head
    if kind == "stay":
        name = places.stay(subject, body)[1] or (head.split(" with ", 1)[1] if " with " in head else "")
        name = name or (m[1] if (m := re.search(r"\(([^)]+)\)$", head)) else "")
        out = head.lower().startswith("check out")
        if name:
            return f"Check out of {name}" if out else f"Check in at {name}"
    return head.removeprefix("Tickets: ")


def _bookings(c, first: str, last: str) -> dict[str, list[dict]]:
    """The bookings that emails left on each day, said clearly, with their reference and the email's files."""
    rows = [r for r in c.execute(
        """SELECT r.*, i.title, substr(untext(i.extracted_text), 1, ?) AS body, g.id AS message, g.thread_id, g.account
           FROM reminders r JOIN items i ON i.id = r.item_id LEFT JOIN gmail_messages g ON g.item_id = i.id
           WHERE i.trashed_at IS NULL AND r.done = 0 AND r.due BETWEEN ? AND ? ORDER BY r.due""", (TEXT_READ, first, last))
        if reminders.is_event(r["text"])]
    messages = sorted({r["message"] for r in rows if r["message"]})
    files: dict[str, list[dict]] = {}
    for f in c.execute(f"SELECT message_id, part_id, filename FROM gmail_attachments WHERE message_id IN ({placeholders(messages)})"
                       " AND mime NOT LIKE 'image/%' ORDER BY part_id", messages) if messages else []:
        if not NOT_DOCUMENTS.search(f["filename"]):
            files.setdefault(f["message_id"], []).append(dict(f))
    # Said on the way out only, and the same for the way back.
    refs = {r["item_id"]: m[1] for r in rows for p in r["text"].split(" · ") if (m := REF.match(p))}
    out: dict[str, list[dict]] = {}
    for r in rows:
        head = r["text"].split(" · ")[0]
        title = _worded(r["text"], r["title"], r["body"] or "")
        kind = kind_of(head)
        out.setdefault(r["due"], []).append({
            "key": f"reminder:{r['id']}", "kind": kind, "title": title, "number": (kind == "flight" and _number(head)) or None,
            "ref": None if head.startswith("Check out") else refs.get(r["item_id"]), "email": r["item_id"],
            "email_link": gmail_index.web_link(r["thread_id"], r["account"]) if r["message"] else None,
            "files": files.get(r["message"], []), "said": head, "event": reminders.as_event(reminders._row(r)),
        })
    return out


def _from_calendar(e: dict) -> dict:
    kind = kind_of(e["title"])
    title = re.sub(r"\s*\([^)]*\d[^)]*\)$", "", e["title"]) if kind == "flight" else e["title"]
    return {"key": e["id"], "kind": kind, "title": title, "number": (kind == "flight" and _number(e["title"])) or None,
            "ref": None, "email": None, "email_link": None, "files": [], "event": e}


def _same_booking(booking: dict, entry: dict) -> bool:
    """Whether a booking from an email is the calendar's event `entry`, on the same day."""
    e = entry["event"]
    if booking["kind"] == entry["kind"] and entry["kind"] in ("flight", "train", "stay"):
        if booking["number"] and entry["number"]:
            return booking["number"] == entry["number"]
        both_timed = not e["all_day"] and not booking["event"]["all_day"]
        if entry["kind"] == "stay" or not both_timed or e["start"][11:16] == booking["event"]["start"][11:16]:
            return True
    place = booking["title"].split(" with ", 1)[-1]
    return place_names.about(e["title"], booking["said"]) or place_names.about(place, e["title"])


def _day(events: list[dict], bookings: list[dict]) -> list[dict]:
    """A day's things in order, with an emailed booking folded into the calendar's event for it."""
    entries = [_from_calendar(e) for e in events]
    for b in bookings:
        n = next((n for n, e in enumerate(entries) if not e["email"] and _same_booking(b, e)), None)
        if n is None:
            entries.append(b)
            continue
        e = entries[n]
        # When it is, is the calendar's to say, unless it only has the day.
        when = b["event"] if e["event"]["all_day"] and not b["event"]["all_day"] else e["event"]
        entries[n] = {**e, "title": b["title"] if e["kind"] == "stay" else e["title"], "number": e["number"] or b["number"],
                      "ref": b["ref"], "email": b["email"], "email_link": b["email_link"], "files": b["files"],
                      "event": {**e["event"], **{k: when[k] for k in ("all_day", "start", "end")}}}
    for e in entries:
        e.pop("said", None)
    # Leaving comes before anything else that has no hour, and the rest go by the clock.
    return sorted(entries, key=lambda e: (not e["event"]["all_day"], e["event"]["start"]))


def _notes(c, trip_id: str) -> list[dict]:
    return [dict(r) for r in c.execute(
        """SELECT i.id, i.title, i.icon, i.kind, i.source, substr(i.body_text, 1, 160) AS preview FROM calendar_trip_items t
           JOIN items i ON i.id = t.item_id WHERE t.trip_id = ? AND i.trashed_at IS NULL ORDER BY t.added_at""", (trip_id,))]


def _mentions(c, trip: dict, notes: list[dict]) -> list[dict]:
    """The person's own notes that name the place and aren't with the trip yet, for them to add if they belong."""
    words = re.findall(r"\w+", trip["title"])
    if trip["title"] == "Trip" or len("".join(words)) < 3:
        return []
    have = [n["id"] for n in notes]
    return [dict(r) for r in c.execute(
        f"""SELECT i.id, i.title, i.icon, i.kind, i.source, substr(i.body_text, 1, 160) AS preview FROM items_fts f
            JOIN items i ON i.rowid = f.rowid WHERE items_fts MATCH ? AND i.trashed_at IS NULL
            AND i.source NOT IN ('gmail', 'drive') AND i.id NOT IN ({placeholders(have)}) ORDER BY i.updated_at DESC LIMIT 5""",
        ('{title body} : "' + " ".join(words) + '"', *have))]


def page(trip_id: str) -> dict:
    """A trip with what is on each of its days. Things that come round every week go on without it, so they're left
    out, and so is an event that only says the trip is on."""
    with connect() as c:
        trip = _summary(_row(c, trip_id))
        left_out = {r[0] for r in c.execute("SELECT key FROM calendar_trip_left_out WHERE trip_id = ?", (trip_id,))}
        bookings = _bookings(c, trip["first"], trip["last"])
        notes = _notes(c, trip_id)
        mentions = _mentions(c, trip, notes)
    first = date.fromisoformat(trip["first"])
    count = min((date.fromisoformat(trip["last"]) - first).days + 1, MOST_DAYS)
    got = calendar.days(first, count)
    days, out = [], []
    for d in got["days"]:
        events = []
        for e in d["events"]:
            starts = max(e["start"][:10], trip["first"]) == d["day"]
            about = e["all_day"] and e["end"][:10] > (date.fromisoformat(d["day"]) + timedelta(days=1)).isoformat() \
                and trip["title"].casefold() in e["title"].casefold() and kind_of(e["title"]) == "event"
            if starts and not e.get("repeats") and not about and not e.get("item_id"):
                events.append(e)
        entries = _day(events, bookings.get(d["day"], []))
        out += [e for e in entries if e["key"] in left_out]
        days.append({"day": d["day"], "entries": [e for e in entries if e["key"] not in left_out]})
    return {**trip, "connected": got["connected"], **{k: got[k] for k in ("error", "kept") if got.get(k)},
            "days": days, "left_out": out, "notes": notes, "mentions": mentions}


# ---------- the person's changes ----------


def add(title: str, first: str, last: str, trip_id: str | None = None) -> dict:
    trip_id = trip_id or new_id()
    with transaction() as c:
        c.execute("INSERT OR IGNORE INTO calendar_trips (id, title, first, last, named, dated, created_at) VALUES (?, ?, ?, ?, 1, 1, ?)",
                  (trip_id, title, first, last, now()))
        return _summary(_row(c, trip_id))


def edit(trip_id: str, title: str | None, first: str | None, last: str | None) -> dict:
    with transaction() as c:
        row = _row(c, trip_id)
        to = {"title": title or row["title"], "first": first or row["first"], "last": last or row["last"]}
        if to["last"] < to["first"]:
            raise ValueError("A trip can’t end before it starts.")
        c.execute("UPDATE calendar_trips SET title = ?, first = ?, last = ?, named = ?, dated = ? WHERE id = ?",
                  (*to.values(), row["named"] or to["title"] != row["title"],
                   row["dated"] or (to["first"], to["last"]) != (row["first"], row["last"]), trip_id))
        return _summary(_row(c, trip_id))


def remove(trip_id: str, gone: bool = True) -> None:
    """Take a trip away, or put it back. Its bookings, events and notes stay where they are."""
    with transaction() as c:
        if not c.execute("UPDATE calendar_trips SET removed = ? WHERE id = ?", (int(gone), trip_id)).rowcount:
            raise Missing(trip_id)


def put_note(trip_id: str, item_id: str, on: bool) -> None:
    with transaction() as c:
        _row(c, trip_id)
        if not on:
            c.execute("DELETE FROM calendar_trip_items WHERE trip_id = ? AND item_id = ?", (trip_id, item_id))
        elif c.execute("SELECT 1 FROM items WHERE id = ? AND trashed_at IS NULL", (item_id,)).fetchone():
            c.execute("INSERT OR IGNORE INTO calendar_trip_items VALUES (?, ?, ?)", (trip_id, item_id, now()))
        else:
            raise Missing(item_id)


def leave_out(trip_id: str, key: str, out: bool) -> None:
    with transaction() as c:
        _row(c, trip_id)
        c.execute("INSERT OR IGNORE INTO calendar_trip_left_out VALUES (?, ?)" if out
                  else "DELETE FROM calendar_trip_left_out WHERE trip_id = ? AND key = ?", (trip_id, key))


# ---------- elsewhere ----------


def brief(day: date) -> dict:
    """The trip under way, or the one that starts tomorrow, for Home."""
    with connect() as c:
        found = between(c, day.isoformat(), (day + timedelta(days=1)).isoformat())
    return {"trip": found[0] if found else None}


def records(words: list[str]) -> list[dict]:
    where, params = like(["t.title"], words)
    with connect() as c:
        rows = c.execute(f"SELECT t.* FROM calendar_trips t WHERE t.removed = 0 AND {where} ORDER BY t.first DESC LIMIT 300",
                         params).fetchall()
        return [{"kind": "trip", "id": r["id"], "title": r["title"], "date": r["first"], "link": f"/trips?trip={r['id']}",
                 "text": "\n".join([f"Trip from {r['first']} to {r['last']}",
                                    *(f"Note: {n['title']}" for n in _notes(c, r["id"]) if n["title"])])} for r in rows]


# ---------- the export ----------


def _write() -> Files:
    with connect() as c:
        trips = c.execute("""SELECT t.title, t.first, t.last, (SELECT group_concat(i.title, '; ') FROM calendar_trip_items n
                                 JOIN items i ON i.id = n.item_id AND i.trashed_at IS NULL WHERE n.trip_id = t.id)
                             FROM calendar_trips t WHERE t.removed = 0 ORDER BY t.first DESC""").fetchall()
        clear = c.execute("SELECT day, part FROM calendar_clear ORDER BY day DESC").fetchall()
    if trips:
        yield "Trips.csv", table(("Trip", "First day", "Last day", "Notes"), trips)
    if clear:
        yield "Days kept clear.csv", table(("Day", "Day or evening"), clear)


part = Part("calendar", "Trips", "Your trips, and days you’ve kept clear", ("calendar_trips WHERE removed = 0", "calendar_clear"), _write, (
    # With those taken away, so they aren't found again. The same trip may have been found here from its bookings.
    Kept("calendar_trips", order="first", same=("first", "last", "title"), called="Trips"),
    Kept("calendar_trip_items", refs={"trip_id": "calendar_trips", "item_id": "items"}),
    Kept("calendar_trip_left_out", refs={"trip_id": "calendar_trips"}, with_new="trip_id"),
    Kept("calendar_clear"),
))
