"""Google Calendar: today's events for the Today page, and adding reminders as events. It shares the Google
connection with Drive and Gmail."""

import html
import json
import logging
import re
import threading
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from uuid import uuid4

from . import cached, tenant
from .importers import gdrive

log = logging.getLogger(__name__)

SCOPE = gdrive.CALENDAR_SCOPE
API = "https://www.googleapis.com/calendar/v3"
# Today is opened often; a short cache keeps it quick without showing stale events for long.
CACHE_SECONDS = 300
_cache = cached.Expiring(CACHE_SECONDS)
# Answers other parts of Harbour keep that were made from Google's events: a change to the calendar clears them too.
_others: list[cached.Expiring] = []
# Events as Google sent them for the days last shown, so opening one of them doesn't ask Google again.
_sent = cached.Expiring(CACHE_SECONDS)


def accounts() -> list[str]:
    """The Google accounts whose calendars Harbour shows: allowed by Google, and ticked."""
    return gdrive.with_service("calendar")


def connected() -> bool:
    return bool(accounts())


def choices() -> list[dict]:
    """The calendars a new event can go to, as {id, name}, each by the person's own name for the account."""
    return [{"id": a, "name": gdrive.label_of(a) or gdrive.email_of(a) or "Main account"} for a in accounts()]


WRITER = "calendar_writer"


def writer(chosen: str | None = None) -> str:
    """The account a new event goes to: the one chosen for it, else the one chosen last, else the main one, or the
    first there is when the main one's calendar isn't ticked. An account chosen that can't be used is refused, so an
    event never lands somewhere the person didn't pick."""
    from .db import kv_get

    found = accounts()
    if not found:
        raise gdrive.NotConnected("Google Calendar is not connected")
    if chosen is not None:
        if chosen not in found:
            raise gdrive.NotConnected("That account’s calendar isn’t connected any more. Choose another.")
        return chosen
    last = kv_get(WRITER)
    return last if last in found else gdrive.MAIN if gdrive.MAIN in found else found[0]


def chose(account: str | None) -> None:
    """Remember where the person put an event, for the next one to start there."""
    from .db import kv_set

    if account is not None:
        kv_set(WRITER, account)


def problem(e: gdrive.DriveError) -> tuple[int, str]:
    """What to answer when Google wouldn't change the calendar: the status and why, in words. 403 is for a connection
    that has to be made again, so the page can offer that."""
    if gdrive.needs_reconnect(str(e)):
        return 403, "Reconnect Google in Settings → Connections to change your calendar."
    if gdrive.is_transient(e):
        return 502, "Google Calendar isn't answering right now. Try again in a moment."
    return 502, gdrive.plain(str(e))


def _get(path: str, **params) -> dict:
    return gdrive.call("GET", API + path, params=params, timeout=20).json()


def _time_zone() -> str:
    """The calendar's own zone, so events land at the hour shown in the reminder. It comes with any list of events:
    Harbour's permission covers events, and Google refuses to describe the calendar itself with it."""
    zones = tenant.state("calendar_zones", dict)
    if gdrive.current() not in zones:
        zones[gdrive.current()] = _get("/calendars/primary/events", maxResults=1, fields="timeZone").get("timeZone") or "UTC"
    return zones[gdrive.current()]


def _event(e: dict, description: bool = False, defaults: list[dict] | None = None) -> dict:
    start, end = e.get("start", {}), e.get("end", {})
    return {
        **({"description": e.get("description") or "", "addresses": addresses(e),
            "made_from": made_from(e)["link"]} if description else {}),
        "id": e["id"],
        # When it last changed, so a device can tell whether what it kept of the event still holds.
        "updated": e.get("updated"),
        "title": e.get("summary") or "(No title)",
        "all_day": "date" in start,
        "start": start.get("dateTime") or start.get("date"),
        "end": end.get("dateTime") or end.get("date"),
        "location": e.get("location"),
        "link": e.get("htmlLink"),
        "editable": editable(e),
        "repeats": bool(e.get("recurringEventId") or e.get("recurrence")),
        "guests": len(others(e)),
        "alerts": popups(e, defaults or []),
        "account": gdrive.email_of() if gdrive.current() else None,
        "account_id": gdrive.current(),
        **meeting_of(e),
    }


def popups(e: dict, defaults: list[dict]) -> list[int]:
    """How many minutes before an event the person asked Google to notify them, soonest to it first. `defaults` are the
    calendar's own, for timed events that don't say."""
    asked = e.get("reminders") or {}
    chosen = asked.get("overrides") or [] if not asked.get("useDefault") else [] if "date" in e.get("start", {}) else defaults
    return sorted({r["minutes"] for r in chosen if r.get("method") == "popup" and isinstance(r.get("minutes"), int)})


# What an event was made from, kept with it in Google Calendar: an email's address, or a note's in Harbour.
SOURCE_TITLE, SOURCE_LINK = "harbour_source_title", "harbour_source_link"


def made_from(e: dict) -> dict:
    kept = (e.get("extendedProperties") or {}).get("private") or {}
    return {"title": kept.get(SOURCE_TITLE) or "", "link": kept.get(SOURCE_LINK) or ""}


def others(e: dict) -> list[dict]:
    """Everyone invited but the calendar's owner; rooms aren't people."""
    return [a for a in e.get("attendees") or [] if not a.get("self") and not a.get("resource")]


def addresses(e: dict) -> list[str]:
    """The email addresses of the others invited, less anyone who said no."""
    return [a["email"].lower() for a in others(e) if a.get("email") and a.get("responseStatus") != "declined"]


def declined(e: dict) -> bool:
    """Whether the person said no to it. Such events are left out everywhere; the invitation's email still opens one,
    to change the answer."""
    return any(a.get("self") and a.get("responseStatus") == "declined" for a in e.get("attendees") or [])


def editable(e: dict) -> bool:
    """Whether Google lets the person change an event for everyone: their own, or one whose guests may change it.
    Birthdays, events Gmail made and the like have rules of their own, so those are left to Google."""
    organiser = e.get("organizer") or {}
    return (not organiser or bool(organiser.get("self")) or bool(e.get("guestsCanModify"))) \
        and e.get("eventType", "default") == "default" and not e.get("locked")


def page_of(event_id: str, account: str = "") -> str:
    """The address in Harbour that shows an event. `eventPage` in lib/events.ts writes the same one."""
    return "/calendar?" + urlencode({"event": event_id, **({"account": account} if account else {})})


def event(event_id: str, account: str = "") -> dict | None:
    """One event as Google has it, with everything it says; None when it's gone, or its account isn't ticked."""
    if account not in accounts():
        return None
    mine = f"{tenant.key()}:{account}:"
    for key in reversed(list(_sent)):
        if key.startswith(mine) and event_id in (_sent.fresh(key) or {}):
            return _sent.fresh(key)[event_id]
    with gdrive.using(account):
        try:
            found = _get("/calendars/primary/events/" + quote(event_id, safe=""))
        except gdrive.DriveError as e:
            if re.search(r"API (?:404|410)\b", str(e)):
                return None
            raise
    return None if found.get("status") == "cancelled" or not found.get("start") else found


# Where calls happen: an address for one of these in the location or description makes an event a meeting.
CALL_URL = re.compile(
    r"https://(?:[\w-]+\.)*(?:slack\.com/huddle|"
    r"(?:zoom\.us|zoomgov\.com|meet\.google\.com|teams\.microsoft\.(?:com|us)|teams\.live\.com|teams\.cloud\.microsoft|webex\.com|"
    r"whereby\.com|meet\.jit\.si|gotomeeting\.com|chime\.aws|around\.co|discord\.gg)"
    # The name has to end there: "zoom.us.example.com" is somebody else's.
    r"(?=[/?#\s<>\"'),;]|:\d{1,5}(?:[/?#\s]|$)|\.?(?:\s|$)))[^\s<>\"')]*",
    re.IGNORECASE,
)


# Outlook puts links in invitations behind an address of its own, with the real one inside.
SAFE_LINK = re.compile(r"https://[\w.-]+\.safelinks\.protection\.outlook\.(?:com|us)/[^\s<>\"')]*", re.IGNORECASE)


def _call_in(text: str) -> str | None:
    """The first address of a call in an event's words, which may be HTML."""
    text = html.unescape(text)
    text = SAFE_LINK.sub(lambda m: (parse_qs(urlsplit(m[0]).query).get("url") or [""])[0], text)
    m = CALL_URL.search(text)
    return m[0].rstrip(".,;:!?") if m else None


def meeting_of(e: dict) -> dict:
    """Whether a Google Calendar event is a meeting, and who it's with: other people invited, or a call to join.
    `attendees` names the others (not the calendar's owner, nor rooms), for telling speakers apart later."""
    if "date" in (e.get("start") or {}):
        return {"meeting": False}
    others = [a for a in e.get("attendees") or [] if not a.get("self") and not a.get("resource")
              and a.get("responseStatus") != "declined"]
    if declined(e):
        return {"meeting": False}
    call = e.get("hangoutLink") or next(
        (p.get("uri") for p in (e.get("conferenceData") or {}).get("entryPoints") or [] if p.get("entryPointType") == "video"),
        None,
    )
    if not call:
        call = _call_in(f"{e.get('location') or ''} {e.get('description') or ''}")
    if not others and not call:
        return {"meeting": False}
    return {
        "meeting": True,
        "attendees": [a.get("displayName") or a.get("email", "").split("@")[0] for a in others][:MAX_ATTENDEES],
        "call_url": call,
    }


MAX_ATTENDEES = 30


def _sort_key(e: dict) -> tuple:
    """All-day events first on their day, then by time, comparing times across time zones."""
    try:
        at = datetime.fromisoformat(e["start"]).astimezone() if not e["all_day"] else None
    except ValueError:
        at = None
    return (e["start"][:10], not e["all_day"], at.timestamp() if at else 0)


def _between(begin: datetime, finish: datetime, limit: int, description: bool = False) -> list[dict]:
    """Events on the primary calendar of the account in effect, every page up to `limit`."""
    found: list[dict] = []
    sent: dict[str, dict] = {}
    asked = _sent.cleared
    token = None
    while True:
        page = _get("/calendars/primary/events", timeMin=begin.isoformat(), timeMax=finish.isoformat(),
                    singleEvents="true", orderBy="startTime", maxResults=min(250, limit),
                    **({"pageToken": token} if token else {}))
        items = [e for e in page.get("items", []) if e.get("status") != "cancelled" and not declined(e)]
        found += [_event(e, description, page.get("defaultReminders")) for e in items]
        # Not for the years of events `sync` reads, which are asked for with their descriptions.
        if not description:
            sent.update((e["id"], e) for e in items)
        token = page.get("nextPageToken")
        if not token or len(found) >= limit:
            if sent:
                _sent.put(f"{tenant.key()}:{gdrive.current()}:{begin}:{finish}", sent, asked)
            return found


# What each account's calendar last had, for when it can't be reached. Not emptied by a change, as it's only ever second best.
_last = cached.Expiring(24 * 3600)


def _last_known(account: str, begin: datetime, finish: datetime) -> list[dict] | None:
    """An account's events as they last were, from the newest answer that took in all of this time."""
    kept = [(at, found) for (who, whose, a, b), (at, found) in list(_last.items())
            if (who, whose) == (tenant.key(), gdrive.email_of(account) or account) and a <= begin and finish <= b]
    if not kept:
        return None
    found = max(kept, key=lambda k: k[0])[1]

    def at(e: dict, end: str) -> datetime:
        when = datetime.fromisoformat(e[end])
        return when if when.tzinfo else when.astimezone()

    return [e for e in found if at(e, "start") < finish and at(e, "end") > begin]


def gather(begin: datetime, finish: datetime, limit: int = 1000, missed: list[Exception] | None = None) -> list[dict]:
    """Events from every ticked account's primary calendar, in order. An account that can't be reached gives what it last
    had, as a moment without a connection shouldn't empty the calendar, or is left out; `missed` is given why. Only if all
    of them fail with nothing kept is the first failure raised."""
    found: list[dict] = []
    failures: list[Exception] = []
    for account in accounts():
        with gdrive.using(account):
            try:
                theirs = _between(begin, finish, limit)
                if len(theirs) < limit:
                    _last.put((tenant.key(), gdrive.email_of(account) or account, begin, finish), theirs)
                found += theirs
            except Exception as e:  # noqa: BLE001 - anything but Google's own answers and lost connections is raised
                passing = gdrive.is_transient(e)
                if not passing and not isinstance(e, gdrive.DriveError):
                    raise
                if missed is not None:
                    missed.append(e)
                last = _last_known(account, begin, finish) if passing else None
                if last is None:
                    failures.append(e)
                else:
                    found += last
    if failures and len(failures) == len(accounts()):
        raise failures[0]
    return sorted(found, key=_sort_key)


def events(day: date | None = None, days: int = 1) -> list[dict]:
    """Events on the primary calendars from the start of `day` (today) for `days` days."""
    day = day or date.today()
    key = f"{tenant.key()}:{day}:{days}"
    hit = _cache.fresh(key)
    if hit is not None:
        if isinstance(hit, gdrive.DriveError):
            raise hit
        return hit
    start = datetime.combine(day, datetime.min.time()).astimezone()
    asked = _cache.cleared
    try:
        found = gather(start, start + timedelta(days=days), 50)
    except gdrive.DriveError as e:
        # A failure such as the Calendar API being switched off lasts; asking again on every visit only slows Today.
        _cache.put(key, e, asked)
        raise
    _cache.put(key, found, asked)
    return found


ALERT_DAYS = 8


def events_to_alert() -> list[dict]:
    """The next week's events, for a phone to know when to alert. An account that can't be reached gives what it last
    had, as otherwise a lost connection would take away the alerts already on their way."""
    from .db import kv_get, kv_set

    start = datetime.combine(date.today(), datetime.min.time()).astimezone()
    found: list[dict] = []
    for account in accounts():
        key, kept = f"{tenant.key()}:alerts:{account}:{start}", f"alert_events:{account}"
        hit, asked = _cache.fresh(key), _cache.cleared
        if hit is None:
            with gdrive.using(account):
                try:
                    hit = _between(start, start + timedelta(days=ALERT_DAYS), 1000)
                    if (now_kept := json.dumps(hit)) != kv_get(kept):
                        kv_set(kept, now_kept)
                except gdrive.DriveError:
                    hit = json.loads(kv_get(kept) or "[]")
            _cache.put(key, hit, asked)
        found += hit
    return found


def events_between(start: date, end: date) -> list[dict]:
    """Events from the start of `start` to the start of `end`, every page. Empty when Calendar isn't connected or
    can't be reached: callers use events as a hint, never as something they need."""
    key = f"{tenant.key()}:between:{start}:{end}"
    hit = _cache.fresh(key)
    if hit is not None:
        return [] if isinstance(hit, gdrive.DriveError) else hit
    if not connected():
        return []
    begin = datetime.combine(start, datetime.min.time()).astimezone()
    finish = datetime.combine(end, datetime.min.time()).astimezone()
    asked = _cache.cleared
    try:
        found = gather(begin, finish)
    except Exception:  # noqa: BLE001 - a hint only; try again once the cache runs out
        _cache.put(key, [], asked)
        return []
    _cache.put(key, found, asked)
    return found


SYNC_YEARS_BACK = 10
SYNC_YEARS_AHEAD = 2
SYNC_LIMIT = 50000


def sync() -> int:
    """Keep every ticked account's events from ten years back to two ahead in calendar_events, so search and Ask
    find them by meaning and without asking Google each time. An account that fails keeps what it had."""
    from .db import kv_set, now, placeholders, transaction

    begin = datetime.combine(date.today().replace(day=1), datetime.min.time()).astimezone()
    begin = begin.replace(year=begin.year - SYNC_YEARS_BACK)
    finish = begin.replace(year=begin.year + SYNC_YEARS_BACK + SYNC_YEARS_AHEAD)
    ticked = accounts()
    stored = 0
    for account in ticked:
        with gdrive.using(account):
            try:
                found = _between(begin, finish, SYNC_LIMIT, description=True)
            except gdrive.DriveError:
                continue
        rows = [(account, e["id"], e["title"], e.get("description") or "", e.get("location") or "", e["start"], e["end"],
                 int(e["all_day"]), e.get("link"), " ".join(e["addresses"]), e["made_from"]) for e in found if e.get("start")]
        with transaction() as c:
            c.execute("DELETE FROM calendar_events WHERE account = ?", (account,))
            c.executemany("INSERT OR REPLACE INTO calendar_events (account, id, title, description, location, start, end, all_day, link, "
                          "guests, made_from) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        stored += len(rows)
    with transaction() as c:
        # Accounts no longer ticked take their events with them.
        marks = placeholders(ticked)
        c.execute(f"DELETE FROM calendar_events WHERE account NOT IN ({marks})" if ticked else "DELETE FROM calendar_events",
                  ticked)
    kv_set("calendar_synced_at", now())
    return stored


def synced() -> bool:
    from .db import kv_get

    return bool(kv_get("calendar_synced_at"))


SEARCH_TERMS = 3


def search(terms: list[str], limit: int = 100) -> list[dict]:
    """Events, past or future, whose title, description or location holds any of `terms`, from every ticked
    account. Google matches whole words, so each term is asked for on its own; callers rank what comes back.
    Empty when Calendar isn't connected or can't be reached: search and Ask treat events as extra, never needed."""
    terms = sorted({t.lower() for t in terms if t}, key=len, reverse=True)[:SEARCH_TERMS]
    if not terms or not connected():
        return []
    key = f"{tenant.key()}:search:{' '.join(sorted(terms))}"
    hit = _cache.fresh(key)
    if hit is not None:
        return hit
    found: dict[tuple, dict] = {}
    for account in accounts():
        with gdrive.using(account):
            for term in terms:
                try:
                    # Recurring events come back once, as their series, rather than as every occurrence.
                    page = _get("/calendars/primary/events", q=term, maxResults=min(250, limit))
                except Exception:  # noqa: BLE001 - one account or term failing leaves the rest
                    continue
                for e in page.get("items", []):
                    if e.get("status") != "cancelled" and not declined(e) and (e.get("start") or {}):
                        found.setdefault((account, e["id"]), _event(e, description=True))
    result = sorted(found.values(), key=_sort_key, reverse=True)
    _cache.put(key, result)
    return result


TIME_IN_TEXT = re.compile(r"·\s*(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?(?=\s|$|·)", re.IGNORECASE)


def time_in(text: str) -> tuple[int, int] | None:
    """A booking's time from reminder text: "· 08:25" or "· 2:45pm"."""
    m = TIME_IN_TEXT.search(text)
    if not m or not (m[2] or m[3]):
        return None
    h, minute = int(m[1]), int(m[2] or 0)
    if m[3] and m[3].lower() == "pm" and h < 12:
        h += 12
    if m[3] and m[3].lower() == "am" and h == 12:
        h = 0
    return (h, minute) if h < 24 and minute < 60 else None


def add(text: str, day: date, description: str = "", minutes: int = 60, account: str | None = None) -> dict:
    """Add a reminder as an event: at the time in its text if there is one, otherwise all day."""
    with gdrive.using(writer(account)):
        made = _add(text, day, description, minutes)
    chose(account)
    return made


def _add(text: str, day: date, description: str, minutes: int) -> dict:
    title = text.split(" · ")[0]
    at = time_in(text)
    if at:
        start = datetime.combine(day, datetime.min.time()).replace(hour=at[0], minute=at[1])
        zone = _time_zone()
        when = {
            "start": {"dateTime": start.isoformat(), "timeZone": zone},
            "end": {"dateTime": (start + timedelta(minutes=minutes)).isoformat(), "timeZone": zone},
        }
    else:
        when = {"start": {"date": day.isoformat()}, "end": {"date": (day + timedelta(days=1)).isoformat()}}
    body = {"summary": title, "description": description, **when}
    made = gdrive.call("POST", API + "/calendars/primary/events", json=body, timeout=20).json()
    clear_cache()
    return _event(made)


def keep(seconds: float) -> cached.Expiring:
    """Somewhere to keep answers made from Google's events, emptied whenever the calendar changes."""
    _others.append(kept := cached.Expiring(seconds))
    return kept


def clear_cache() -> None:
    """Forget every event kept, wherever it is kept, after a change to the calendar."""
    global _changes
    for kept in (_cache, _sent, *_others):
        kept.clear()
    # Only once they're empty: an answer with the new version must not be made from what was kept.
    with _changes_lock:
        _changes += 1


# ---------- noticing changes ----------

_BOOT = uuid4().hex[:8]
_changes = 0
_changes_lock = threading.Lock()
# Nothing was kept before Harbour started. A minute's grace for a clock that is a little ahead of Google's.
_started = datetime.now(UTC) - timedelta(minutes=1)


def version() -> str:
    """Names the calendar as Harbour knows it now; it's another after any change, here or in Google. A device that kept
    days made from an earlier one asks for them again. Read it before the events an answer is made from, so that an answer
    a change overtook is taken for the old one it is."""
    return f"{_BOOT}-{_changes}"


def watch() -> bool:
    """Notice events added, changed or deleted in Google, or by a guest's answer, within seconds. Google's own push needs a
    public address, which Harbour doesn't have, so this asks each calendar what has changed since the last time."""
    from .scheduler import queue_once

    changed = False
    for account in accounts():
        with gdrive.using(account):
            if not gdrive.last_error():
                changed = _changed_in_google() or changed
    if not changed:
        return False
    clear_cache()
    # Search and Ask read their own copy of the calendar.
    return queue_once("calendar_sync", priority=-3)


def _changed_in_google() -> bool:
    # For each account, when the last change seen was made, and the deleted events seen since.
    seen: dict[str, tuple[datetime, set]] = tenant.state("calendar_seen", dict)
    account = gdrive.current()
    since, known = seen.get(account, (_started, set()))
    try:
        # Deleted events are listed too, as cancelled, whenever `updatedMin` is given.
        page = _get("/calendars/primary/events", updatedMin=since.isoformat(), maxResults=250, fields="items(id,etag,status,updated)")
    except Exception as e:  # noqa: BLE001 - asked again in seconds, also while there's no connection
        if not re.search(r"API 410\b", str(e)):
            log.debug("calendar: couldn't check for changes: %s", e)
            return False
        # Nothing has changed for so long that Google won't look that far back.
        seen[account] = datetime.now(UTC) - timedelta(minutes=1), set()
        return True
    items = page.get("items") or []
    # `updatedMin` takes in the last change seen as well.
    later = [at for e in items if e.get("updated") and (at := datetime.fromisoformat(e["updated"])) > since]
    # Google doesn't say when an event was deleted, and goes on listing it, so those are told apart by which they are.
    deleted = {(e["id"], e.get("etag")) for e in items if e.get("status") == "cancelled" and not e.get("updated")}
    seen[account] = max([since, *later]), deleted
    return bool(later or deleted - known)
