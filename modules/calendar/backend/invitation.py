"""An invitation that came by email: which event it is, and answering it.

Google puts most invitations in the calendar by itself, so the event there is the one shown and answered, as it is now
rather than as it was when the email was sent. One that isn't there (sent from elsewhere, or to a calendar that only
takes invitations from people it knows) is answered with an email of the kind every calendar understands, and added.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from email.message import EmailMessage
from zoneinfo import ZoneInfo

from tzlocal.windows_tz import win_tz

from app import contacts, gcal, mailboxes
from app.db import kv_get, kv_set
from app.importers import gdrive

from . import change
from .event import ANSWERS, _name

MAX_TEXT = 200_000
MOST_PEOPLE = 200
ADDRESS = re.compile(r"[^\s@,;:<>\"]+@[^\s@,;:<>\"]+")


class Unreadable(ValueError):
    """Not an invitation Harbour can make sense of."""


# ---------- reading ----------


@dataclass
class Line:
    params: dict[str, str]
    value: str


@dataclass
class Invitation:
    method: str
    uid: str
    title: str
    start: date | datetime
    end: date | datetime
    # The zone it is written in, which a series needs to stay at the same hour all year.
    zone: str | None
    location: str = ""
    notes: str = ""
    sequence: int = 0
    # For one time out of a series: when the series would have had it.
    instead_of: date | datetime | None = None
    recurrence: list[str] = field(default_factory=list)
    organiser: dict = field(default_factory=dict)
    guests: list[dict] = field(default_factory=list)


PROPERTY = re.compile(r'([\w-]+)((?:;[\w-]+=(?:"[^"]*"|[^";:,]*)(?:,(?:"[^"]*"|[^";:,]*))*)*):(.*)', re.DOTALL)
PARAM = re.compile(r';([\w-]+)=((?:"[^"]*"|[^";:])*)')
ESCAPED = re.compile(r"\\([nN,;\\])")


def _plain(value: str) -> str:
    return ESCAPED.sub(lambda m: "\n" if m[1] in "nN" else m[1], value).strip()


def read(text: str) -> Invitation:
    """The first event in a calendar file. Its series, when it has one, comes before any changes to it."""
    try:
        return _read(text)
    except (OverflowError, ValueError) as e:
        # A day before the first there is or after the last, or a number longer than any.
        raise e if isinstance(e, Unreadable) else Unreadable(str(e)[:200]) from e


def _read(text: str) -> Invitation:
    method, event, inside = "", {}, []
    for raw in re.sub(r"\r?\n[ \t]", "", text[:MAX_TEXT]).splitlines():
        m = PROPERTY.fullmatch(raw)
        if not m:
            continue
        name, value = m[1].upper(), m[3]
        if name == "BEGIN":
            inside.append(value.strip().upper())
        elif name == "END":
            if inside and inside.pop() == "VEVENT":
                break
        elif inside == ["VCALENDAR"] and name == "METHOD":
            method = value.strip().upper()
        elif inside == ["VCALENDAR", "VEVENT"]:
            params = {p[1].upper(): p[2].strip('"') for p in PARAM.finditer(m[2])}
            event.setdefault(name, []).append(Line(params, value))

    def first(name: str) -> Line | None:
        return (event.get(name) or [None])[0]

    def said(name: str) -> str:
        line = first(name)
        return _plain(line.value) if line else ""

    starts, uid = first("DTSTART"), said("UID")
    if not starts or not uid:
        raise Unreadable("no event in it")
    start = _when(starts)
    if ends := first("DTEND"):
        end = _when(ends)
    else:
        end = start + (_length(said("DURATION")) or timedelta(days=0 if isinstance(start, datetime) else 1))
    organiser = first("ORGANIZER")
    return Invitation(
        method=method, uid=uid, title=said("SUMMARY") or "(No title)", start=start, end=end,
        zone=str(start.tzinfo) if isinstance(start, datetime) and isinstance(start.tzinfo, ZoneInfo) else None,
        location=said("LOCATION"), notes=said("DESCRIPTION"),
        sequence=int(said("SEQUENCE")) if said("SEQUENCE").isdecimal() else 0,
        instead_of=_when(first("RECURRENCE-ID")) if first("RECURRENCE-ID") else None,
        recurrence=[f"RRULE:{line.value.strip()}" for line in event.get("RRULE", [])]
        + [_except(at) for line in event.get("EXDATE", []) for at in _whens(line)],
        organiser=_person(organiser) if organiser else {},
        guests=[p for p in (_person(line) for line in event.get("ATTENDEE", [])) if p][:MOST_PEOPLE],
    )


def _zone(name: str) -> ZoneInfo:
    """A zone by the name calendars give it. Outlook uses Windows' own names, and some put a path in front."""
    parts = name.strip("/").rsplit("/", 3)
    for known in (win_tz.get(name), *("/".join(parts[-n:]) for n in (3, 2, 1))):
        try:
            if known:
                return ZoneInfo(known)
        except (KeyError, ValueError, OSError):
            continue
    raise Unreadable(f"a time zone called {name[:60]}")


def _when(line: Line) -> date | datetime:
    return _whens(line)[0]


def _whens(line: Line) -> list[date | datetime]:
    out: list[date | datetime] = []
    for value in line.value.strip().split(","):
        try:
            if len(value) == 8:
                out.append(datetime.strptime(value, "%Y%m%d").date())
            elif value.endswith("Z"):
                out.append(datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC))
            else:
                # A time with no zone is on the clock wherever you are.
                zone = _zone(line.params["TZID"]) if line.params.get("TZID") else ZoneInfo(gcal._time_zone())
                out.append(datetime.strptime(value, "%Y%m%dT%H%M%S").replace(tzinfo=zone))
        except ValueError as e:
            raise Unreadable(str(e)) from e
    return out


LENGTH = re.compile(r"\+?P(?:(\d{1,4})W)?(?:(\d{1,5})D)?(?:T(?:(\d{1,5})H)?(?:(\d{1,6})M)?(?:(\d{1,7})S)?)?")


def _length(value: str) -> timedelta | None:
    m = LENGTH.fullmatch(value)
    if not m:
        return None
    weeks, days, hours, minutes, seconds = (int(x or 0) for x in m.groups())
    return timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds)


def _utc(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _except(at: date | datetime) -> str:
    return f"EXDATE:{_utc(at)}" if isinstance(at, datetime) else f"EXDATE;VALUE=DATE:{at:%Y%m%d}"


GOOGLE = {"ACCEPTED": "accepted", "DECLINED": "declined", "TENTATIVE": "tentative"}


def _person(line: Line) -> dict:
    address = re.sub(r"^mailto:", "", line.value.strip(), flags=re.IGNORECASE)
    if not ADDRESS.fullmatch(address):
        return {}
    name = line.params.get("CN", "").strip()
    return {"email": address, **({"displayName": name} if name and name != address else {}),
            "responseStatus": GOOGLE.get(line.params.get("PARTSTAT", "").upper(), "needsAction")}


# ---------- which event it is ----------


def _same(address: str) -> str:
    """An address as Gmail sees it, which ignores dots and anything after a plus in its own."""
    name, _, domain = address.lower().partition("@")
    if domain in ("gmail.com", "googlemail.com"):
        return name.split("+")[0].replace(".", "") + "@gmail.com"
    return f"{name}@{domain}"


def _me() -> str:
    return gdrive.email_of() or ""


def _is_me(address: str) -> bool:
    return bool(address) and _same(address) in {_same(a) for a in contacts.my_addresses() | {_me()} if a}


def _find(inv: Invitation) -> tuple[dict | None, bool]:
    """The invitation's event in the calendar of the account in effect, and whether it was there but has gone."""
    found = change._call("GET", iCalUID=inv.uid, showHiddenInvitations="true", showDeleted="true").get("items") or []
    here = [e for e in found if e.get("status") != "cancelled" and e.get("start")]
    series = next((e for e in here if not e.get("recurringEventId")), None)
    if inv.instead_of is None:
        event = series or next(iter(here), None)
        return event, not event and bool(found)

    def replaced(e: dict) -> bool:
        was = e.get("originalStartTime")
        return bool(was) and _is_at(change._starts(was), inv.instead_of)

    if one := next((e for e in found if replaced(e)), None):
        return (None, True) if one.get("status") == "cancelled" else (one, False)
    if series and series.get("recurrence"):
        at = inv.instead_of
        asked = at.isoformat() if isinstance(at, datetime) else f"{at.isoformat()}T00:00:00Z"
        times = change._call("GET", change._at(series["id"]) + "/instances", originalStart=asked).get("items") or []
        event = next((e for e in times if replaced(e) and e.get("status") != "cancelled"), None)
        return event, not event
    return series, not series and bool(found)


def _is_at(a: date | datetime, b: date | datetime) -> bool:
    return isinstance(a, datetime) == isinstance(b, datetime) and a == b


def _to_google(at: date | datetime) -> dict:
    return {"dateTime": at.isoformat()} if isinstance(at, datetime) else {"date": at.isoformat()}


def _as_event(inv: Invitation) -> dict:
    """The invitation as Google would keep it, for one that isn't in the calendar."""
    # An account without a calendar has no zone of its own; the times say theirs.
    zone = inv.zone or ("UTC" if _by_email_alone(gdrive.current()) else gcal._time_zone())
    guests = [{**g, "self": True} if _is_me(g["email"]) else g for g in inv.guests]
    if not any(g.get("self") for g in guests):
        # Sent on by someone else, or to a group.
        guests.append({"email": _me(), "self": True, "responseStatus": "needsAction"})
    return {
        "iCalUID": inv.uid, "summary": inv.title, "location": inv.location, "description": inv.notes, "sequence": inv.sequence,
        **{k: {**_to_google(at), **({"timeZone": zone} if isinstance(at, datetime) else {})}
           for k, at in (("start", inv.start), ("end", inv.end))},
        "organizer": {k: v for k, v in inv.organiser.items() if k != "responseStatus"}, "attendees": guests,
        **({"recurrence": inv.recurrence} if inv.recurrence else {}),
    }


def _by_email_alone(account: str) -> bool:
    """Whether an account has mail but no calendar Harbour can keep the event in, as every one that isn't Google's."""
    return account in mailboxes.others()


ANSWERED = "mail_invitations"
MOST_ANSWERED = 300


def _which(inv: Invitation) -> str:
    """An invitation, and a changed one apart from it, since that asks again."""
    return f"{inv.uid[:300]} {inv.instead_of or ''} {inv.sequence}"


def _answered() -> dict[str, dict]:
    """What invitations were answered, for an account with no calendar to say so."""
    return json.loads(kv_get(gdrive.key(ANSWERED)) or "{}")


def _look_at_email(inv: Invitation) -> dict:
    event = _as_event(inv)
    said = _answered().get(_which(inv)) or {}
    return {
        "state": "cancelled" if inv.method == "CANCEL" else "open",
        "event": gcal._event({"id": "", **event}),
        "my_answer": said.get("answer") or "none",
        "my_note": said.get("note") or "",
        "invited_by": _name(event["organizer"]) or None,
        "moved": False,
        # Answering tells whoever sent it, and puts nothing in a calendar.
        "email_only": True,
    }


def _answer_by_email(text: str, reply: str, note: str | None) -> None:
    inv = _readable(text)
    if inv.method != "REQUEST":
        raise change.Gone
    if not (mailboxes.enabled() and mailboxes.current().can_act()):
        raise change.Refused("Harbour can’t send from this account. Sign in to it again in Settings.")
    me = next(a for a in _as_event(inv)["attendees"] if a.get("self"))
    was = _answered()
    kept = note if note is not None else (was.get(_which(inv)) or {}).get("note") or ""
    _send(inv, {**me, "responseStatus": change.ANSWERS[reply]}, reply, kept)
    now = {**{k: v for k, v in was.items() if k != _which(inv)}, _which(inv): {"answer": reply, "note": kept}}
    kv_set(gdrive.key(ANSWERED), json.dumps(dict(list(now.items())[-MOST_ANSWERED:])))


def look(text: str, account: str) -> dict | None:
    """What an email's calendar file asks, and what has been answered. None when it asks nothing of this person: their
    own event, someone's answer to it, or a file that only lists an event."""
    if not _by_email_alone(account) and account not in gcal.accounts():
        return {"state": "off"} if re.search(r"^METHOD:REQUEST\s*$", text, re.IGNORECASE | re.MULTILINE) else None
    with gdrive.using(account):
        try:
            inv = read(text)
        except Unreadable:
            return None
        if inv.method not in ("REQUEST", "CANCEL") or _is_me(inv.organiser.get("email", "")):
            return None
        if _by_email_alone(account):
            return _look_at_email(inv)
        raw, gone = _find(inv)
        if raw and (raw.get("organizer") or {}).get("self"):
            return None
        shown = raw or {"id": "", **_as_event(inv)}
        me = next((a for a in shown.get("attendees") or [] if a.get("self")), None)
        event = gcal._event(shown)
        return {
            "state": "cancelled" if inv.method == "CANCEL" else "gone" if gone else "open",
            # Without an id when it isn't in the calendar yet.
            "event": event,
            "my_answer": ANSWERS.get(me.get("responseStatus") or "", "none") if me else None,
            "my_note": (me or {}).get("comment") or "",
            "invited_by": _name(shown.get("organizer") or {}) or None,
            # The email says another time than the calendar does now.
            "moved": bool(raw) and not event["repeats"] and not _is_at(change._starts(raw["start"]), inv.start),
        }


# ---------- answering ----------

SAID = {"yes": "Accepted", "maybe": "Maybe", "no": "Declined"}


def _readable(text: str) -> Invitation:
    try:
        return read(text)
    except Unreadable as e:
        raise change.Refused("Harbour can’t read this invitation. Answer it from the email itself.") from e


def answer(text: str, account: str, reply: str, note: str | None) -> None:
    """Answer an invitation, tell whoever sent it, and keep it in the calendar."""
    if _by_email_alone(account):
        with gdrive.using(account):
            return _answer_by_email(text, reply, note)
    with change._using(account):
        inv = _readable(text)
        raw, gone = _find(inv)
        if gone or inv.method != "REQUEST":
            raise change.Gone
        if raw:
            change.answer(raw["id"], account, reply, "all" if raw.get("recurrence") else "this", note)
            return
        body = _as_event(inv)
        me = next(a for a in body["attendees"] if a.get("self"))
        me["responseStatus"] = change.ANSWERS[reply]
        if note is not None:
            me["comment"] = note
        # Sent first: adding it again does no harm, but an answer nobody got would look as if it had been sent.
        _send(inv, me, reply, note or "")
        change._call("POST", "/import", body)
    change._done(account)


def _send(inv: Invitation, me: dict, reply: str, note: str) -> None:
    to = inv.organiser.get("email")
    if not to:
        raise change.Refused("This invitation doesn’t say who to answer.")
    message = EmailMessage()
    message["To"], message["From"] = to, _me()
    message["Subject"] = re.sub(r"\s+", " ", f"{SAID[reply]}: {inv.title}")[:300]
    message.set_content(f"{SAID[reply]}: {inv.title}\n" + (f"\n{note}\n" if note else ""))
    message.add_alternative(_reply(inv, me, note), subtype="calendar", params={"method": "REPLY"})
    mailboxes.current().send(message, small=True)


def _reply(inv: Invitation, me: dict, note: str) -> str:
    """The answer as a calendar file, which is how the sender's calendar learns of it (RFC 5546)."""
    def written(value: str) -> str:
        return re.sub(r"([\\;,])", r"\\\1", value).replace("\r", "").replace("\n", "\\n")

    def when(name: str, at: date | datetime) -> str:
        return f"{name}:{_utc(at)}" if isinstance(at, datetime) else f"{name};VALUE=DATE:{at:%Y%m%d}"

    lines = ["BEGIN:VCALENDAR", "PRODID:-//Harbour//Calendar//EN", "VERSION:2.0", "METHOD:REPLY", "BEGIN:VEVENT",
             f"UID:{written(inv.uid)}", f"SEQUENCE:{inv.sequence}", f"DTSTAMP:{_utc(datetime.now(UTC))}",
             when("DTSTART", inv.start), when("DTEND", inv.end),
             *([when("RECURRENCE-ID", inv.instead_of)] if inv.instead_of else []),
             f"ORGANIZER:mailto:{inv.organiser['email']}",
             f"ATTENDEE;PARTSTAT={me['responseStatus'].upper()}:mailto:{me['email']}",
             f"SUMMARY:{written(inv.title)}", *([f"COMMENT:{written(note)}"] if note else []),
             "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(_folded(line) for line in lines) + "\r\n"


def _folded(line: str) -> str:
    """Lines are at most 75 bytes, carried on after a space."""
    out, size = "", 0
    for c in line:
        n = len(c.encode())
        if size + n > 73:
            out, size = out + "\r\n ", 1
        out, size = out + c, size + n
    return out
