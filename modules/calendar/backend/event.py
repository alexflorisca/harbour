"""One event, opened: what the days leave out, such as who is coming, its notes and its files."""

import logging
import re
from datetime import date

from bs4 import BeautifulSoup, NavigableString, Tag

from app import gcal, meetings, related, reminders, task_needs, unrelated
from app.importers import gdrive

log = logging.getLogger(__name__)

ANSWERS = {"accepted": "yes", "tentative": "maybe", "declined": "no"}
# More than Google lets anyone invite: the form sends back everyone it was given, so one left out would be uninvited.
MOST_PEOPLE = 1000
# Google stops at 8,192 characters; an invitation from elsewhere may not.
MAX_NOTES = 20_000


# What an event can be made from (gcal.made_from).
SOURCE = r"^(https://mail\.google\.com/[^\s\"'<>]{1,900}|/email\?mail=m[0-9a-f]{27}|/\?item=[0-9a-f]{32})$"


def details(event_id: str, account: str) -> dict | None:
    """The event as the days have it, plus the rest. None when it's gone from the calendar."""
    raw = gcal.event(event_id, account)
    if not raw:
        return None
    with gdrive.using(account):
        event = gcal._event(raw)
        calendar = (gdrive.label_of() or gdrive.email_of()) if len(gcal.accounts()) > 1 else None
    me = next((a for a in raw.get("attendees") or [] if a.get("self")), None)
    organiser = raw.get("organizer") or {}
    note = meetings.note_for(event)
    return {
        **event,
        "location": event["location"] or _rooms(raw),
        "people": [{"name": _name(a), "email": a.get("email") or "", "answer": ANSWERS.get(a.get("responseStatus") or "")}
                   for a in gcal.others(raw)][:MOST_PEOPLE],
        "invited_by": _name(organiser) if me and not organiser.get("self") and _name(organiser) else None,
        # Only for something the person was invited to: their own events need no answer.
        "my_answer": ANSWERS.get(me.get("responseStatus") or "", "none") if me and not organiser.get("self") else None,
        "notes": notes(raw.get("description") or ""),
        "files": [{"title": f.get("title") or "File", "link": f["fileUrl"]}
                  for f in raw.get("attachments") or [] if _web(f.get("fileUrl"))],
        "calendar": calendar,
        "note": note,
        "source": _source(raw),
        "related": _related(raw, note),
    }


def booking(event_id: str) -> dict | None:
    """A booking found in an email, or in a note, opened as an event: when it is, its reference, and every email about it.
    None when it's gone."""
    r = reminders.booking(event_id)
    if not r:
        return None
    event = reminders.as_event(r)
    refused = unrelated.to(unrelated.event(event_id))
    emails = task_needs.of_booking(r["item_id"], date.fromisoformat(r["due"]), refused)
    found = _with(event["title"], [], None, r["item_id"], event_id, event["start"])
    # Its title is often only "Appointment with" someone, which all their emails say, so what they send around then is mostly
    # about other bookings. Only an email that says the day is about this one.
    found = {**(found or {"named": [], "tasks": [], "notes": [], "mail": None}), "emails": emails, "files": []}
    # What follows the title is its time, which the event has, and a reference to quote.
    said = [p for p in r["text"].split(" · ")[1:] if not gcal.time_in(f"· {p}")]
    return {
        **event,
        "link": r["calendar_link"],
        "people": [], "invited_by": None, "my_answer": None, "files": [], "calendar": None, "note": None,
        "notes": [{"text": "\n".join(re.sub(r"^ref ", "Reference ", p) for p in said)}] if said else [],
        "source": None if r["item_source"] == "gmail" else {"title": r["item_title"] or "", "link": f"/?item={r['item_id']}"},
        "related": found,
    }


def _source(raw: dict) -> dict | None:
    source = gcal.made_from(raw)
    return source if re.match(SOURCE, source["link"]) else None


def _related(raw: dict, note: dict | None) -> dict | None:
    return _with(raw.get("summary") or "", gcal.addresses(raw), raw.get("recurringEventId"), note["id"] if note else None,
                 raw.get("id"), (raw.get("start") or {}).get("dateTime") or (raw.get("start") or {}).get("date"))


def _with(*event) -> dict | None:
    """What else in Harbour goes with the event. It is extra, so failing to find it leaves the event as it is."""
    try:
        return related.with_event(*event)
    except Exception:
        log.exception("couldn't find what goes with an event")
        return None


def _name(person: dict) -> str:
    return person.get("displayName") or (person.get("email") or "").split("@")[0]


def _rooms(raw: dict) -> str | None:
    return ", ".join(_name(a) for a in raw.get("attendees") or [] if a.get("resource")) or None


def _web(address: str | None) -> bool:
    return bool(re.match(r"https?://", address or "", re.IGNORECASE))


# How to join, which Google Meet adds between two lines like this: the call has a button of its own.
MEET = re.compile(r"-::~:~::~[:~-]{0,200}(.{0,4000}?)-::~:~::~[:~-]{0,200}", re.DOTALL)
RULE = re.compile(r"^[ \t]*[_\-=*~.]{5,}[ \t]*$", re.MULTILINE)
ADDRESS = re.compile(r"https?://[^\s<>\"']{1,2000}", re.IGNORECASE)
LINES = {"p", "div", "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "tr", "table"}
HIDDEN = ("script", "style", "head", "title", "template", "noscript")


def notes(description: str) -> list[dict]:
    """An event's description, which may be HTML or plain text, as pieces of text to show one after another: `{text}`,
    or `{text, href}` for a link. It comes from whoever sent the invitation, so none of its HTML is passed on."""
    soup = BeautifulSoup(MEET.sub("", description[:MAX_NOTES]), "html.parser")
    for tag in soup(HIDDEN):
        tag.decompose()
    pieces: list[dict] = []
    _read(soup, pieces, None)
    return _tidy(pieces)


def _read(node: Tag, pieces: list[dict], href: str | None) -> None:
    for child in node.children:
        if isinstance(child, Tag):
            block = child.name in LINES
            if block:
                _new_line(pieces)
            if child.name == "br":
                pieces.append({"text": "\n"})
            elif child.name == "li":
                pieces.append({"text": "• "})
            link = str(child.get("href") or "").strip() if child.name == "a" else ""
            _read(child, pieces, link if _web(link) else href)
            if block:
                _new_line(pieces)
        elif type(child) is NavigableString:
            pieces += [{"text": str(child), "href": href}] if href else _addresses(str(child))


def _new_line(pieces: list[dict]) -> None:
    """A line of its own for what comes next, unless it already has one."""
    before = next((p["text"] for p in reversed(pieces) if p["text"].strip(" \t")), "\n")
    if not before.rstrip(" \t").endswith("\n"):
        pieces.append({"text": "\n"})


def _addresses(text: str) -> list[dict]:
    """Plain text with the web addresses in it as links."""
    out, at = [], 0
    for m in ADDRESS.finditer(text):
        address = m[0].rstrip(".,;:!?)]}")
        out += [{"text": text[at:m.start()]}, {"text": address, "href": address}]
        at = m.start() + len(address)
    return [*out, {"text": text[at:]}]


def _tidy(pieces: list[dict]) -> list[dict]:
    """Neighbouring text joined, at most one blank line in a row, and none at either end."""
    joined: list[dict] = []
    for p in pieces:
        if joined and "href" not in p and "href" not in joined[-1]:
            joined[-1]["text"] += p["text"]
        else:
            joined.append(dict(p))
    for p in joined:
        text = p["text"].replace("\r", "").replace("\u00a0", " ")
        if "href" in p:
            p["text"] = " ".join(text.split())
        else:
            # Spaces at the ends of a line go, but not those beside a link.
            text = re.sub(r"[ \t]+", " ", RULE.sub("", text)).replace(" \n", "\n")
            p["text"] = re.sub(r"\n{3,}", "\n\n", text)
    joined = [p for p in joined if p["text"]]
    if joined:
        joined[0]["text"] = joined[0]["text"].lstrip()
        joined[-1]["text"] = joined[-1]["text"].rstrip()
    return [p for p in joined if p["text"]]
