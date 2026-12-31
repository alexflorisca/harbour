"""Dates worth remembering from emails: bookings (flights, hotels, trains, tables, tickets, appointments) and things
to do by a date (pay, reply, renew). Each becomes a reminder on the email, so it shows in Upcoming and the calendar feed."""

import re
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from .db import new_id, now
from .months import MONTHS

SOURCE = "email"
MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
WEEKDAY = r"(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+)?"
NO_YEAR = r"(?!,?\s*\d{4})(?![/.\d])"
DATES = [
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})\b"), "dmy"),
    (re.compile(rf"\b{DAY}\s+{MON},?\s+(\d{{4}})\b", re.IGNORECASE), "d_mon_y"),
    (re.compile(rf"\b{MON}\s+{DAY},?\s+(\d{{4}})\b", re.IGNORECASE), "mon_d_y"),
    (re.compile(rf"\b{DAY}\s+{MON}{NO_YEAR}", re.IGNORECASE), "d_mon"),
    (re.compile(rf"\b{MON}\s+{DAY}\b{NO_YEAR}", re.IGNORECASE), "mon_d"),
]
TIME = re.compile(r"^[^.\n]{0,50}?\b(?:at\s+)?(\d{1,2}[:.]\d{2}\s*(?:am|pm)?|\d{1,2}\s*(?:am|pm))\b", re.IGNORECASE)
_NAMED_DAY = re.compile(r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+$", re.IGNORECASE)
_WEEK = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
# How far back a day without a year can be, when its weekday says it is this year's.
_LATELY = timedelta(days=183)
NOT_THE_DAY = re.compile(r"(?:booked|ordered|issued|sent|purchased|booking date|order date|date of issue|invoice date)"
                         r"\W{0,3}(?:on\W{0,3})?$", re.IGNORECASE)


@dataclass(frozen=True)
class Found:
    day: date
    start: int
    end: int


def find_dates(text: str, sent: date) -> list[Found]:
    """Every date in the text, in reading order. A date without a year is taken as the next one on or after the day
    the email was sent, since emails talk about what's coming, unless its weekday says it has just been."""
    out: dict[int, Found] = {}
    taken: set[int] = set()
    for pattern, kind in DATES:
        for m in pattern.finditer(text):
            if m.start() in taken:
                continue
            try:
                if kind == "ymd":
                    d = date(int(m[1]), int(m[2]), int(m[3]))
                elif kind == "dmy":
                    d = date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), int(m[2]), int(m[1]))
                elif kind == "d_mon_y":
                    d = date(int(m[3]), MONTHS[m[2][:3].lower()], int(m[1]))
                elif kind == "mon_d_y":
                    d = date(int(m[3]), MONTHS[m[1][:3].lower()], int(m[2]))
                else:
                    day, month = (m[1], m[2]) if kind == "d_mon" else (m[2], m[1])
                    d = date(sent.year, MONTHS[month[:3].lower()], int(day))
                    if d < sent - timedelta(days=1):
                        named = _NAMED_DAY.search(text[max(0, m.start() - 14):m.start()])
                        if not (named and _WEEK[d.weekday()] == named[1].lower() and sent - d <= _LATELY):
                            d = d.replace(year=sent.year + 1)
            except (ValueError, KeyError):
                continue
            out[m.start()] = Found(d, m.start(), m.end())
            taken.update(range(m.start(), m.end()))
    return sorted(out.values(), key=lambda f: f.start)


def time_after(text: str, f: Found) -> str:
    m = TIME.match(text[f.end:f.end + 70])
    return re.sub(r"\s+", "", m[1].replace(".", ":")).lower() if m else ""


SENDER_NOISE = re.compile(r"\b(?:no-?reply|do-?not-?reply|notifications?|orders?|bookings?|info|hello|team|support|"
                          r"customer (?:service|care)|mailer|news(?:letter)?)\b", re.IGNORECASE)
SUBJECT_NOISE = re.compile(r"^\s*(?:(?:re|fwd?)\s*:\s*|subject\s*:\s*|\[[^\]]{1,30}\]\s*|your\s+)+", re.IGNORECASE)
# Newsletters carry an unsubscribe link; only their subjects that are about your account or money count.
BULK = re.compile(r"\bunsubscribe\b", re.IGNORECASE)
PERSONAL = re.compile(r"\b(?:invoice|payment|pay|bill|statement|renew(?:al)?|subscription|account|expir\w*|tax|"
                      r"booking|appointment|reservation|order|policy|contract|action required|reminder|overdue)\b",
                      re.IGNORECASE)


def who(sender: str) -> str:
    """'Willow Yoga Studio <noreply@willow.example>' as 'Willow Yoga Studio'; '' for a bare address."""
    name = re.sub(r"\s*<[^>]*>\s*", "", sender).strip().strip('"')
    if "@" in name:
        return ""
    name = re.sub(r"\s*[|·\-–]\s*$", "", SENDER_NOISE.sub("", name)).strip(" -–|·,")
    return re.sub(r"\s{2,}", " ", name)[:40]


def clean_subject(subject: str) -> str:
    s = SUBJECT_NOISE.sub("", subject).strip(" :-–")
    return (s[:1].upper() + s[1:])[:80] if s else subject[:80]


def _with(text: str, sender: str) -> str:
    return f"{text} ({sender})" if sender and sender.lower() not in text.lower() else text


# ---------- bookings ----------

BOOKING_SUBJECT = re.compile(
    r"\b(?:booking|booked|reservation|reserved|confirm(?:ed|ation)|itinerary|e-?tickets?|tickets?|your (?:trip|stay|"
    r"flight|journey|visit|table)|appointment|check[- ]in|boarding pass)\b", re.IGNORECASE)
NOT_BOOKING = re.compile(r"\b(?:cancel(?:l)?ed|cancellation|refund|newsletter|% off|sale|deals?|offer|win|survey|"
                         r"review your|rate your|how was)\b", re.IGNORECASE)
KINDS = [
    ("Flight", re.compile(r"\b(?:flight|boarding pass|airline|airways|terminal|gate|easyjet|ryanair|jet2)\b", re.I)),
    ("Train", re.compile(r"\b(?:train|rail|trainline|eurostar|lner|avanti|gwr|coach|platform)\b", re.I)),
    ("Hotel", re.compile(r"\b(?:hotel|your stay|check-?in date|check-?out|airbnb|booking\.com|"
                         r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|extra)[ -]nights?\b|nights? (?:stay|in|at)\b|guest ?house)", re.I)),
    ("Table", re.compile(r"\b(?:table for|restaurant|opentable|dinner|lunch reservation|covers)\b", re.I)),
    ("Car hire", re.compile(r"\b(?:car hire|car rental|pick-?up location|drop-?off)\b", re.I)),
    ("Appointment", re.compile(r"\b(?:appointment|consultation|clinic|dentist|surgery|vets?)\b", re.I)),
    ("Tickets", re.compile(r"\b(?:tickets?|concert|gig|theatre|show|admission|event|venue|doors open)\b", re.I)),
]
# When tickets can be bought isn't when anything is on, and says that there are none yet.
SALE_OPENS = re.compile(r"\b(?:tickets?|bookings?|sales?)\b[^\n]{0,40}\b(?:go(?:es|ing)? (?:live|on sale)|(?:on sale|available|released|open|live) "
                        r"(?:from|on|at)\b)[^\n]{0,60}$", re.IGNORECASE | re.MULTILINE)
SALE_BEFORE = re.compile(SALE_OPENS.pattern.removesuffix("$") + r"\Z", re.IGNORECASE)
HELD = re.compile(r"\b(?:your (?:e-?)?tickets?|you(?:['’]ve| have) (?:booked|bought|reserved)|order (?:number|no)|confirmed|"
                  r"thank(?:s| you) for (?:booking|your (?:booking|order|purchase)))\b", re.IGNORECASE)
TRAVEL = {"Flight", "Train"}
WITH_SOMEONE = {"Appointment", "Table", "Hotel"}
REF = re.compile(r"\b(?:booking|confirmation|reservation|reference|ref|pnr)\s{0,20}(?:number|no\.?|code|#)?\s{0,20}[:#]?\s{0,20}"
                 r"((?-i:[A-Z0-9][A-Z0-9-]{4,13}))\b", re.IGNORECASE)
FLIGHT_NO = re.compile(r"\bflight\s{0,20}(?:number|no\.?)?\s{0,20}:?\s{0,20}([A-Z0-9]{2}\s?\d{2,4})\b", re.IGNORECASE)
CHECK_OUT = re.compile(r"\b(?:check[- ]?out|departure date|return(?:ing)?|inbound)\W{0,15}" + WEEKDAY + "$", re.IGNORECASE)


def _ref(text: str) -> str:
    for m in REF.finditer(text):
        value = m[1]
        if any(ch.isdigit() for ch in value) or value.isupper():
            return value.upper()
    return ""


def booking(subject: str, text: str, sent: date, sender: str = "") -> list[dict]:
    """The reminders a booking confirmation should leave: the day itself and, for stays and return trips, the day
    you leave. Empty when the email isn't a booking."""
    if not BOOKING_SUBJECT.search(subject) or NOT_BOOKING.search(subject):
        return []
    kind = next((k for k, rx in KINDS if rx.search(subject)), None) or next((k for k, rx in KINDS if rx.search(text)), None)
    if not kind:
        return []
    if SALE_OPENS.search(text) and not HELD.search(f"{subject}\n{text}"):
        return []
    dates = [f for f in find_dates(text, sent) if f.day >= sent and not NOT_THE_DAY.search(text[max(0, f.start - 30):f.start])
             and not SALE_BEFORE.search(text[max(0, f.start - 120):f.start])]
    if not dates:
        return []
    first = dates[0]
    ref = _ref(text)
    flight = FLIGHT_NO.search(text) if kind == "Flight" else None
    label = kind + (f" {flight[1].replace(' ', '').upper()}" if flight else "")
    title = clean_subject(subject)
    # For a visit, who it's with says more than the subject ("Thanks for booking"); for travel the subject does.
    head = f"{label} with {sender}" if sender and kind in WITH_SOMEONE else f"{label}: {title}"
    found = [{"date": first.day.isoformat(), "what": " · ".join(filter(None, [head, time_after(text, first),
                                                                             f"ref {ref}" if ref else ""])),
              "kind": label, "time": time_after(text, first)}]
    for f in dates[1:]:
        if f.day > first.day and CHECK_OUT.search(text[max(0, f.start - 40):f.start]):
            what = {"Hotel": "Check out", "Car hire": "Return the car"}.get(kind, f"{kind} back")
            at = time_after(text, f) if kind in TRAVEL else ""
            found.append({"date": f.day.isoformat(), "what": _with(f"{what}: {title}", sender) + (f" · {at}" if at else "")})
            break
    return found


# ---------- cancelled and moved bookings ----------

CANCELLED = re.compile(r"\b(?:cancel(?:l)?ed|cancellation|cancelling|no longer (?:going ahead|taking place|able to))\b", re.I)
MOVED = re.compile(r"\b(?:reschedul\w*|moved|postponed|new (?:date|time)|changed?|amended|updated)\b", re.I)
ABOUT_A_BOOKING = re.compile(
    r"\b(?:booking|booked|reservation|appointment|session|consultation|class|visit|table|stay|flight|train|ticket|"
    r"event|order)s?\b", re.I)
NEW_DATE = re.compile(r"(?:\bto|\bfor|new (?:date|time)|now|moved to|instead)\W{0,12}" + WEEKDAY + "$", re.I)

# The same as a heading over the new date, often with a line drawn under it: "New appointment details are as follows:".
NEW_HEADING = re.compile(r"\bnew\b[^\n]{0,60}\b(?:details|dates?|times?|appointment|booking)\b[^\n]{0,40}\n[\s_=*-]*" + WEEKDAY + "$", re.I)
# "Weekly from 4 November to 18 November" says how long something goes on, not that it has moved.
REPEATS = re.compile(r"\b(?:daily|weekly|fortnightly|monthly|every|each|repeats?)\b[^\n]{0,80}\bfrom\b[^\n]{0,40}\bto\W{0,12}" + WEEKDAY + "$", re.I)


def _is_new(before: str) -> bool:
    """Whether what comes before a date says it is the one something has moved to."""
    return bool(NEW_HEADING.search(before) or (NEW_DATE.search(before[-40:]) and not REPEATS.search(before)))


def change(subject: str, text: str, sent: date, sender: str = "") -> dict | None:
    """What an email cancelling or moving a booking says: who it's with, the day it was for and, when moved, the
    new day. None for any other email, and for newsletters ("cancel any time", "changes to our terms")."""
    head = f"{subject}\n{text[:600]}"
    cancelled = CANCELLED.search(subject) or (CANCELLED.search(text[:400]) and ABOUT_A_BOOKING.search(subject))
    moved = not cancelled and MOVED.search(subject) and ABOUT_A_BOOKING.search(subject)
    if not (cancelled or moved) or not ABOUT_A_BOOKING.search(head) or (BULK.search(text) and not PERSONAL.search(subject)):
        return None
    dates = [f for f in find_dates(text, sent) if f.day >= sent - timedelta(days=1)
             and not NOT_THE_DAY.search(text[max(0, f.start - 30):f.start])]
    new = next((f for f in dates if _is_new(text[max(0, f.start - 250):f.start])), None) if moved else None
    old = next((f for f in dates if f is not new), None)
    if moved and not new:
        return None
    return {"who": sender or clean_subject(subject), "day": old.day.isoformat() if old else None,
            "new_day": new.day.isoformat() if new else None, "new_time": time_after(text, new) if new else "", "ref": _ref(text),
            # The booking as it is now, read from where its new date is.
            "now": booking(subject, text[new.start:], sent, sender)[:1] if new else []}


def _cancel_reminders(c: sqlite3.Connection, item_id: str, ch: dict, sent: date) -> None:
    """Take down the reminders an earlier email left for the booking this one cancels or moves. A move leaves one
    reminder on the new day, worded as before but with the new time."""
    from . import place_names

    rows = c.execute(
        """SELECT r.id, r.item_id, r.due, r.text FROM reminders r WHERE r.done = 0 AND r.item_id != ?
           AND r.source IN ('email', 'auto') AND r.due >= ?""", (item_id, (sent - timedelta(days=1)).isoformat())).fetchall()
    hits = [r for r in rows if (ch["ref"] and ch["ref"] in r["text"])
            or (place_names.about(ch["who"], r["text"]) and (not ch["day"] or abs(
                (date.fromisoformat(r["due"]) - date.fromisoformat(ch["day"])).days) <= 1))]
    if not ch["day"] and not ch["ref"]:
        hits = sorted(hits, key=lambda r: r["due"])[:1]
    for r in hits:
        c.execute("DELETE FROM reminders WHERE id = ?", (r["id"],))
        if ch["new_day"]:
            head, *rest = [p for p in r["text"].split(" · ") if not TIME.match(p)]
            text = " · ".join(filter(None, [head, ch["new_time"], *rest]))
            c.execute("INSERT OR IGNORE INTO reminders (id, item_id, due, text, source, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                      (new_id(), r["item_id"], ch["new_day"], text, SOURCE, now()))


def _note_change(c: sqlite3.Connection, item_id: str, subject: str, text: str, sent: date, sender: str) -> dict | None:
    """Keeps what an email says about a booking being cancelled or moved, and returns it. None for any other email."""
    ch = change(subject, text, sent, who(sender))
    if not ch:
        c.execute("DELETE FROM plan_changes WHERE item_id = ?", (item_id,))
        return None
    c.execute("INSERT OR REPLACE INTO plan_changes (item_id, who, day, new_day, ref, sent) VALUES (?, ?, ?, ?, ?, ?)",
              (item_id, ch["who"], ch["day"], ch["new_day"], ch["ref"], sent.isoformat()))
    _cancel_reminders(c, item_id, ch, sent)
    return ch


def _called_off(c: sqlite3.Connection, item_id: str, d: dict, sent: date) -> bool:
    """Whether another, later email already cancelled or moved the booking a reminder is for."""
    from . import place_names

    for r in c.execute("SELECT who, day, ref FROM plan_changes WHERE sent >= ? AND item_id != ?", (sent.isoformat(), item_id)):
        if r["ref"] and r["ref"] in d["what"]:
            return True
        if place_names.about(r["who"], d["what"]) and (r["day"] is None or abs(
                (date.fromisoformat(r["day"]) - date.fromisoformat(d["date"])).days) <= 1):
            return True
    return False


# ---------- things to do by a date ----------

DEADLINE = re.compile(
    r"\b(pay(?:ment)?|due|respond|reply|rsvp|renew(?:al)?|submit|complete|sign|return|book|register|confirm|apply)"
    r"\b[^.\n]{0,40}?\b(?:by|before|on or before|no later than|until)\s+" + WEEKDAY + "$"
    r"|\b(deadline|due date|expir(?:es|y date|ing)|closing date|last day)\b[^.\n]{0,15}?(?:is|:|on)?\s*" + WEEKDAY + "$",
    re.IGNORECASE)
NOT_DEADLINE = re.compile(r"\b(?:offer|sale|discount|voucher|% off|promo|deal|points|subscribe|unsubscribe|"
                          r"delivered|deliver|arriv|dispatch|ship)", re.IGNORECASE)
ACTIONS = {"pay": "Pay", "payment": "Pay", "due": "Pay", "respond": "Reply", "reply": "Reply", "rsvp": "Reply",
           "renew": "Renew", "renewal": "Renew", "expires": "Renew", "expiring": "Renew", "expiry date": "Renew"}


def deadlines(subject: str, text: str, sent: date, sender: str = "") -> list[dict]:
    """'Please pay by 15 January', 'RSVP by Friday 12 December', 'your passport expires on …': one reminder each.
    None from newsletters, unless the subject is about your account or money."""
    if BULK.search(text) and not PERSONAL.search(subject):
        return []
    found: dict[str, dict] = {}
    title = clean_subject(subject)
    for f in find_dates(text, sent):
        if f.day < sent:
            continue
        before = text[max(0, f.start - 70):f.start]
        m = DEADLINE.search(before)
        sentence = re.split(r"[.\n]", before)[-1]
        if not m or NOT_DEADLINE.search(sentence):
            continue
        word = (m[1] or m[2]).lower()
        action = ACTIONS.get(word) or ("Deadline" if m[2] else word.capitalize())
        found.setdefault(f.day.isoformat(), {"date": f.day.isoformat(), "what": _with(f"{action}: {title}", sender)})
    return list(found.values())[:3]


def found_in(subject: str, text: str, sent: date, sender: str = "") -> list[dict]:
    name = who(sender)
    found = booking(subject, text, sent, name)
    booked = {d["date"] for d in found}
    return found + [d for d in deadlines(subject, text, sent, name) if d["date"] not in booked]


def _already(c: sqlite3.Connection, item_id: str, d: dict) -> bool:
    """The same date and wording from another email, or the same booking at the same time: a reminder email or a
    change notice for something already in Upcoming."""
    from . import place_names

    if c.execute("SELECT 1 FROM reminders WHERE due = ? AND text = ? AND item_id != ?", (d["date"], d["what"][:200], item_id)).fetchone():
        return True
    if d.get("moved") and any(place_names.about(d["moved"], r["text"]) for r in c.execute(
            "SELECT text FROM reminders WHERE due = ? AND item_id != ?", (d["date"], item_id))):
        return True
    if d.get("time"):
        return bool(c.execute(
            "SELECT 1 FROM reminders WHERE due = ? AND item_id != ? AND text LIKE ? AND text LIKE ?",
            (d["date"], item_id, f"{d['kind']}%", f"%{d['time']}%")).fetchone())
    return False


def _wanted(c: sqlite3.Connection, item_id: str, subject: str, text: str, sent: date, sender: str) -> list[dict]:
    """What the email asks to be remembered, once any booking it cancels or moves is put right. For one that has moved
    that is its new day, which counts only when no earlier email's reminder could be moved to it."""
    ch = _note_change(c, item_id, subject, text, sent, sender)
    found = [{**d, "moved": ch["who"]} for d in ch["now"] if d["date"] == ch["new_day"]] if ch else found_in(subject, text, sent, sender)
    return [d for d in found if not _already(c, item_id, d) and not _called_off(c, item_id, d, sent)]


def remember(c: sqlite3.Connection, item_id: str, subject: str, text: str, sent: date, sender: str = "",
             add: bool = True) -> int:
    """Store what the email asks you to remember as reminders on it. Past dates and repeats are skipped. Without `add`
    only the bookings it changes are put right."""
    earliest = date.today().isoformat()
    added = 0
    for d in _wanted(c, item_id, subject, text, sent, sender):
        if not add or d["date"] < earliest:
            continue
        added += c.execute(
            "INSERT OR IGNORE INTO reminders (id, item_id, due, text, source, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (new_id(), item_id, d["date"], d["what"][:200], SOURCE, now()),
        ).rowcount
    return added


def refresh(c: sqlite3.Connection, item_id: str, subject: str, text: str, sent: date, sender: str = "") -> None:
    """Re-read an email already indexed: reword its reminders, drop ones it no longer gives (newsletters, repeats),
    and keep whether each was ticked. Reminders the user added or edited are left alone."""
    earliest = date.today().isoformat()
    wanted = {d["date"]: d for d in _wanted(c, item_id, subject, text, sent, sender)}
    for r in c.execute("SELECT id, due, done FROM reminders WHERE item_id = ? AND source = ?", (item_id, SOURCE)).fetchall():
        d = wanted.pop(r["due"], None)
        if d:
            c.execute("UPDATE OR IGNORE reminders SET text = ? WHERE id = ?", (d["what"][:200], r["id"]))
        elif not r["done"]:
            c.execute("DELETE FROM reminders WHERE id = ?", (r["id"],))
    for d in wanted.values():
        if d["date"] >= earliest:
            c.execute(
                "INSERT OR IGNORE INTO reminders (id, item_id, due, text, source, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (new_id(), item_id, d["date"], d["what"][:200], SOURCE, now()))
