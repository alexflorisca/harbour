"""Adding, changing, moving, answering and deleting Google Calendar events.

Google keeps a repeating event as one series, and each time it happens as an event of its own that can differ from it.
So a change can be to one of them, to the series, or to this one and those after it, which Google has no call for: the
series is ended before it and a new one started, as Google Calendar itself does.
"""

import uuid
from datetime import date, datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

from app import gcal
from app.db import transaction
from app.importers import gdrive
from app.scheduler import queue_once

from . import calendar, repeats

EVENTS = "/calendars/primary/events"
ANSWERS = {"yes": "accepted", "maybe": "tentative", "no": "declined"}
# What a new series takes from the one it carries on.
CARRIED = ("summary", "description", "location", "attendees", "reminders", "colorId", "visibility", "transparency",
           "guestsCanModify", "guestsCanInviteOthers", "guestsCanSeeOtherGuests", "conferenceData", "attachments", "extendedProperties")


class Gone(LookupError):
    """The event isn't in the calendar any more."""


class Refused(ValueError):
    """Something that can't be done to this event, in words for the person."""


def _call(method: str, path: str = "", body: dict | None = None, **params) -> dict:
    try:
        r = gdrive.call(method, gcal.API + EVENTS + path, params=params, timeout=20, **({"json": body} if body is not None else {}))
    except gdrive.DriveError as e:
        if "API 404" in str(e) or "API 410" in str(e):
            raise Gone from e
        raise
    return r.json() if method != "DELETE" else {}


def _at(event_id: str) -> str:
    return "/" + quote(event_id, safe="")


def _get(event_id: str) -> dict:
    """The event as it is now: changing what was fetched a while ago could undo someone else's change."""
    found = _call("GET", _at(event_id))
    if found.get("status") == "cancelled":
        raise Gone
    return found


def _opened(event_id: str, scope: str) -> dict:
    """The event a change is for. Search opens a repeating event as its whole series, shown as the first of its times,
    so "just this one" is that time and never the series."""
    raw = _get(event_id)
    if scope != "this" or not raw.get("recurrence"):
        return raw
    first = raw["start"].get("dateTime") or f"{raw['start']['date']}T00:00:00Z"
    times = _call("GET", _at(raw["id"]) + "/instances", originalStart=first).get("items") or []
    one = next((e for e in times if _first(e, raw) and e.get("status") != "cancelled"), None)
    if not one:
        raise Refused("Open the one you mean from the calendar, so only that one changes.")
    return one


def _write(method: str, path: str, body: dict, tell: bool) -> dict:
    if method == "POST":
        # Nothing to clear on something new.
        body = {k: {x: y for x, y in v.items() if y is not None} if k in ("start", "end") else v for k, v in body.items()}
    return _call(method, path, body, sendUpdates="all" if tell else "none", conferenceDataVersion=1, supportsAttachments="true")


def _using(account: str):
    if account not in gcal.accounts():
        raise Gone
    return gdrive.using(account)


def _done(account: str, gone: str | None = None) -> None:
    """Show the change everywhere: the days, and search and Ask, whose copy of the calendar is read again."""
    calendar.changed()
    if gone:
        with transaction() as c:
            c.execute("DELETE FROM calendar_events WHERE account = ? AND id = ?", (account, gone))
    queue_once("calendar_sync", priority=-3)


# ---------- when ----------


def _zone_of(raw: dict) -> str:
    return (raw.get("start") or {}).get("timeZone") or gcal._time_zone()


def _starts(when: dict) -> date | datetime:
    """A start or an end as Google writes it, in the event's own zone: a date when it's all day."""
    if "dateTime" not in when or not when["dateTime"]:
        return date.fromisoformat(when["date"])
    at = datetime.fromisoformat(when["dateTime"].replace("Z", "+00:00"))
    zone = ZoneInfo(when["timeZone"]) if when.get("timeZone") else None
    # Google may leave the offset out when it names the zone.
    return at.replace(tzinfo=zone) if at.tzinfo is None else at.astimezone(zone) if zone else at


def _day(at: date | datetime) -> date:
    return at.date() if isinstance(at, datetime) else at


def _times(start: date | datetime, length: timedelta, zone: str) -> dict:
    """`start` and `end` for Google. Both ways of saying each are sent, so the one not used is cleared."""
    if not isinstance(start, datetime):
        return {"start": {"date": start.isoformat(), "dateTime": None, "timeZone": None},
                "end": {"date": (start + length).isoformat(), "dateTime": None, "timeZone": None}}
    # Added as real time, so an event across a clock change keeps its length.
    end = (start.astimezone(ZoneInfo("UTC")) + length).astimezone(start.tzinfo)
    return {k: {"dateTime": t.replace(tzinfo=None).isoformat(), "timeZone": zone, "date": None}
            for k, t in (("start", start), ("end", end))}


def _asked(fields: dict, zone: str) -> tuple[date | datetime, timedelta]:
    """The start asked for, in `zone`, and how long it lasts. The time is on the clock of the person's device."""
    day = date.fromisoformat(fields["day"])
    if not fields.get("at"):
        last = date.fromisoformat(fields["last"]) if fields.get("last") else day
        return day, last - day + timedelta(days=1)
    there = ZoneInfo(fields.get("zone") or zone)
    at = datetime.combine(day, datetime.strptime(fields["at"], "%H:%M").time(), there)
    return at.astimezone(ZoneInfo(zone)), timedelta(minutes=fields.get("minutes") or 60)


# ---------- adding ----------


def _body(fields: dict, raw: dict | None = None) -> dict:
    """What was asked for in Google's words, apart from when it is and how it repeats."""
    body: dict = {google: fields[name] for name, google in (("title", "summary"), ("location", "location"), ("notes", "description"))
                  if fields.get(name) is not None}
    if fields.get("guests") is not None:
        there = (raw or {}).get("attendees") or []
        if (raw or {}).get("attendeesOmitted"):
            raise Refused("It has too many guests to change here. Change them in Google Calendar.")
        wanted = {g.lower(): g for g in fields["guests"]}
        were = None if fields.get("guests_were") is None else {g.lower() for g in fields["guests_were"]}
        # Those already invited keep their answers, and the person and any room stay. So does anyone the person never
        # saw on the list, whom they can't have meant to take off it.
        kept = [a for a in there if a.get("self") or a.get("resource") or (a.get("email") or "").lower() in wanted
                or (were is not None and (a.get("email") or "").lower() not in were)]
        have = {(a.get("email") or "").lower() for a in kept}
        body["attendees"] = kept + [{"email": g} for low, g in wanted.items() if low not in have]
    if fields.get("meet") is True:
        body["conferenceData"] = {"createRequest": {"requestId": uuid.uuid4().hex, "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
    elif fields.get("meet") is False:
        body["conferenceData"] = None
    if source := fields.get("source"):
        # Only this copy of the event has it, so nobody invited learns which email or note it came from.
        body["extendedProperties"] = {"private": {gcal.SOURCE_TITLE: source["title"], gcal.SOURCE_LINK: source["link"]}}
    return body


def _rule(fields: dict, start: date | datetime, zone: str) -> list[str]:
    until = date.fromisoformat(fields["until"]) if fields.get("until") else None
    if until and until < _day(start):
        raise Refused("It can’t stop repeating before it starts.")
    return repeats.rule(fields["repeat"], until, not isinstance(start, datetime), ZoneInfo(zone))


def create(fields: dict, tell: bool = False) -> dict:
    """An event on the primary calendar of the `account` chosen for it, or of the one new events go to."""
    account = gcal.writer(fields.get("account"))
    with gdrive.using(account):
        zone = fields.get("zone") or gcal._time_zone()
        start, length = _asked(fields, zone)
        body = {**_body(fields), **_times(start, length, zone)}
        if rule := _rule(fields, start, zone) if fields.get("repeat") else []:
            body["recurrence"] = rule
        made = gcal._event(_write("POST", "", body, tell))
    gcal.chose(fields.get("account"))
    _done(account)
    return made


# ---------- changing ----------


def repeat_of(event_id: str, account: str) -> dict:
    with _using(account):
        raw = _get(event_id)
        if raw.get("recurringEventId"):
            raw = _get(raw["recurringEventId"])
        start = _starts(raw["start"])
        return repeats.read(raw.get("recurrence") or [], _day(start), ZoneInfo(_zone_of(raw)))


def edit(event_id: str, account: str, fields: dict, scope: str, tell: bool) -> dict:
    """Change the fields sent and nothing else. Returns the event changed; a series that was split or changed whole
    comes back as the series."""
    with _using(account):
        raw = _opened(event_id, scope)
        if not gcal.editable(raw):
            raise Refused("Only whoever set this event up can change it.")
        series = _series(raw)
        if series and scope == "following" and _first(raw, series) and fields.get("repeat") != "never":
            scope = "all"
        if not series or scope == "this":
            if series and fields.get("repeat"):
                raise Refused("How it repeats can’t change for just one of them.")
            made = _edit_one(raw, fields, tell)
        elif scope == "all":
            made = _edit_series(raw, series, fields, tell)
        else:
            made = _split(raw, series, fields, tell)
        result = gcal._event(made)
    _done(account)
    return result


def _series(raw: dict) -> dict | None:
    """The series an event is one of, or is."""
    if raw.get("recurringEventId"):
        return _get(raw["recurringEventId"])
    return raw if raw.get("recurrence") else None


def _edit_one(raw: dict, fields: dict, tell: bool) -> dict:
    zone, body = _zone_of(raw), _body(fields, raw)
    if fields.get("day"):
        start, length = _asked(fields, zone)
        body |= _times(start, length, zone)
    if fields.get("repeat"):
        start = _asked(fields, zone)[0] if fields.get("day") else _starts(raw["start"])
        body["recurrence"] = _rule(fields, start, zone)
        # Google needs to know the zone of anything that repeats.
        if not fields.get("day"):
            body |= _times(start, _starts(raw["end"]) - _starts(raw["start"]), zone)
    return _write("PATCH", _at(raw["id"]), body, tell)


def _edit_series(raw: dict, series: dict, fields: dict, tell: bool) -> dict:
    """Every one of them. The series moves by as many days as this one was moved, and takes its new time."""
    if fields.get("repeat") == "never":
        raise Refused("To stop it repeating, change this one and those after it.")
    zone, body = _zone_of(series), _body(fields, series)
    first = _starts(series["start"])
    start, length = first, _starts(series["end"]) - first
    if fields.get("day"):
        asked, length = _asked(fields, zone)
        was = _starts(raw["start"])
        was = was.astimezone(ZoneInfo(zone)) if isinstance(was, datetime) else was
        day = _day(first) + (_day(asked) - _day(was))
        start = datetime.combine(day, asked.time(), ZoneInfo(zone)) if isinstance(asked, datetime) else day
        body |= _times(start, length, zone)
    if fields.get("repeat"):
        body["recurrence"] = _rule(fields, start, zone)
        body |= _times(start, length, zone)
    elif _day(start) != _day(first) or isinstance(start, datetime) != isinstance(first, datetime):
        body["recurrence"] = _shifted(series, _day(first), start)
    return _write("PATCH", _at(series["id"]), body, tell)


def _split(raw: dict, series: dict, fields: dict, tell: bool) -> dict:
    """This one and those after it, as a series of their own. It is made before the old one is cut short, so that
    nothing is lost if Google stops answering in between."""
    zone = _zone_of(series)
    start, length = _starts(raw["start"]), _starts(raw["end"]) - _starts(raw["start"])
    if fields.get("day"):
        start, length = _asked(fields, zone)
    elif isinstance(start, datetime):
        start = start.astimezone(ZoneInfo(zone))
    if fields.get("repeat"):
        rule = _rule(fields, start, zone)
    else:
        recurrence = series.get("recurrence") or []
        done = _times_before(raw, series) if repeats.counts(recurrence) else 0
        rule = repeats.after(_shifted(series, _day(_original(raw, series)), start), done)
    # Said of this one alone, its title or place would otherwise be lost to the series'.
    carried = {k: raw.get(k, series.get(k)) for k in CARRIED if raw.get(k, series.get(k)) is not None}
    body = {**carried, **_body(fields, raw), **_times(start, length, zone), **({"recurrence": rule} if rule else {})}
    made = _write("POST", "", {k: v for k, v in body.items() if v is not None}, tell)
    try:
        _end_before(raw, series, tell=False)
    except Exception:
        # Google may have done it and only its answer been lost, and then the new series is all there is of these
        # times. If it can't say, both are kept: twice in the calendar is better than gone from it.
        if not _changed(series):
            _call("DELETE", _at(made["id"]), sendUpdates="none")
            raise
    return made


def _changed(series: dict) -> bool:
    try:
        return _get(series["id"]).get("recurrence") != series.get("recurrence")
    except Gone:
        return True


def _shifted(series: dict, old: date, start: date | datetime) -> list[str]:
    """The series' rule for a new start, which may have become all day or stopped being so."""
    try:
        rule = repeats.shifted(series.get("recurrence") or [], old, _day(start))
        return repeats.retimed(rule, not isinstance(start, datetime), ZoneInfo(_zone_of(series)))
    except repeats.CantShift as e:
        raise Refused("It repeats in a way that can’t move to another day. Move just this one, or choose how it repeats again.") from e


def _original(raw: dict, series: dict) -> date | datetime:
    """When the series would have this one, in the series' zone, wherever it has been moved since."""
    at = _starts(raw.get("originalStartTime") or raw["start"])
    return at.astimezone(ZoneInfo(_zone_of(series))) if isinstance(at, datetime) else at


def _first(raw: dict, series: dict) -> bool:
    return _original(raw, series) == _starts(series["start"])


def _times_before(raw: dict, series: dict) -> int:
    """How many times the series has happened before this one, counting any that were deleted."""
    at, count, token = _original(raw, series), 0, None
    while True:
        page = _call("GET", _at(series["id"]) + "/instances", showDeleted="true", maxResults=2500,
                     **({"pageToken": token} if token else {}))
        count += sum(_original(e, series) < at for e in page.get("items", []))
        token = page.get("nextPageToken")
        if not token:
            return count


def _end_before(raw: dict, series: dict, tell: bool) -> None:
    if _first(raw, series):
        _call("DELETE", _at(series["id"]), sendUpdates="all" if tell else "none")
        return
    rule = repeats.ended_before(series.get("recurrence") or [], _original(raw, series))
    _write("PATCH", _at(series["id"]), {"recurrence": rule}, tell)


# ---------- answering and deleting ----------


def answer(event_id: str, account: str, reply: str, scope: str, note: str | None = None) -> None:
    """`note` goes to whoever sent the invitation, with the answer. None leaves any already sent as it is."""
    with _using(account):
        raw = _opened(event_id, scope)
        if scope == "all" and raw.get("recurringEventId"):
            raw = _get(raw["recurringEventId"])
        people = raw.get("attendees") or []
        if not any(a.get("self") for a in people):
            raise Refused("There is no invitation to answer.")
        said = {"responseStatus": ANSWERS[reply], **({"comment": note} if note is not None else {})}
        people = [{**a, **said} if a.get("self") else a for a in people]
        # Told whatever happens: someone outside Google only learns the answer from the email.
        _write("PATCH", _at(raw["id"]), {"attendees": people}, tell=True)
    _done(account)


def delete(event_id: str, account: str, scope: str, tell: bool) -> None:
    with _using(account):
        raw = _opened(event_id, scope)
        series = _series(raw) if scope != "this" else None
        if not series:
            _call("DELETE", _at(raw["id"]), sendUpdates="all" if tell else "none")
        elif scope == "all":
            _call("DELETE", _at(series["id"]), sendUpdates="all" if tell else "none")
        elif not gcal.editable(raw):
            raise Refused("Only whoever set this event up can end it from here on.")
        else:
            _end_before(raw, series, tell)
    _done(account, gone=event_id)
