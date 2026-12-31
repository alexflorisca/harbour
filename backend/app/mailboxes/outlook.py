"""Outlook: Outlook.com, Hotmail and Microsoft 365, through Microsoft Graph.

An email there is in one folder, so archiving, trashing and labelling all move it, and `move` remembers where from. Its
ids survive a move (Graph's "immutable" ids, which `microsoft.call` always asks for) but are too long for addresses, so
Harbour gives each a shorter one (`connected.short`).

Nothing here deletes an email. The only thing ever taken off one is a file on a draft Harbour has just made.
"""

import base64
import binascii
import hashlib
import json
import logging
import quopri
import re
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from html import escape
from itertools import islice
from typing import Literal
from urllib.parse import quote

import requests

from .. import tenant
from ..db import connect, kv_get, kv_set
from ..importers import gdrive
from . import connected, microsoft, query
from .base import (
    AWAY,
    PROMOTIONS,
    Changes,
    Gone,
    Listing,
    Mailbox,
    MaybeSent,
    Page,
    PartlyMoved,
    Place,
    Ref,
    SignedOut,
    State,
    TooOld,
    is_gone,
    is_selling,
    readable,
)
from .pace import someone_waits

log = logging.getLogger(__name__)

# Microsoft's own names for the folders every mailbox has, and how mail in each is marked in Harbour. Mail in any other
# is marked with the folder itself.
KNOWN = {"inbox": "INBOX", "sentitems": "SENT", "deleteditems": "TRASH", "junkemail": "SPAM", "drafts": "DRAFT",
         "outbox": "DRAFT", "archive": "ARCHIVE", "conversationhistory": "OTHER", "syncissues": "OTHER"}
# Those a mailbox can do without. What Outlook answers about one it doesn't have isn't always "not found".
OPTIONAL = {"outbox", "archive", "conversationhistory", "syncissues"}
PLACES = {"archive": "archive", "trash": "deleteditems", "spam": "junkemail"}
# Mail in these isn't worth finding in a search.
NOT_READ = {"TRASH", "SPAM", "DRAFT", "OTHER"}
FOLDERS_KEPT = 300
MARKS = "id,conversationId,parentFolderId,isRead,isDraft,flag,hasAttachments,receivedDateTime,from"
HEADERS = MARKS + (",sentDateTime,bodyPreview,subject,toRecipients,ccRecipients,bccRecipients,replyTo,internetMessageId,"
                   "internetMessageHeaders")
FULL = HEADERS + ",body"
# Said by Outlook itself, in a form that needs no decoding.
OWN_HEADERS = {"from", "to", "cc", "bcc", "subject", "reply-to", "message-id", "date"}
FILES = "id,name,contentType,size,isInline,microsoft.graph.fileAttachment/contentId"
# As much as Outlook lists at once.
MOST = 1000
# Someone is waiting while these are moved, a few a second.
MOST_OLDER = 1000
SEARCH_PAGES = 5
MOST_SEEN = 300
# Mail said to have gone that Harbour never had, looked up in case it came back. Most of it was thrown away unread.
MOST_STRANGERS = 1000
# A file from this size on goes up in pieces.
LARGE_FILE = 3_000_000
# Limits on what a sender can make as long as they like.
MAX_SUBJECT = 1000
MAX_HEADER = 10_000
MOST_HEADERS = 300
MOST_PEOPLE = 1000
MAX_NAME = 300
# How long an invitation may be, and how many parts that say they are one are looked at.
MOST_CALENDARS = 20
MAX_INVITATION = 400_000
# A conversation's latest emails, which is as many as open at once.
MOST_OPENED = 150
PIECE = 12 * 327_680
SLOW_DOWN = re.compile(r"API 429\b|throttl|too many requests", re.IGNORECASE)
START_AGAIN = re.compile(r"API 410\b|sync ?state|resync", re.IGNORECASE)


@dataclass
class Folder:
    id: str
    name: str
    parent: str
    kind: str | None
    total: int = 0

    @property
    def label(self) -> str:
        return f"Label_{hashlib.sha256(self.id.encode()).hexdigest()[:24]}"


class _FolderGone(gdrive.DriveError):
    """Where a message was to go isn't there any more."""


@dataclass
class _Folders:
    """The folders of one mailbox, as last read."""

    known: dict[str, str] = field(default_factory=dict)
    all: dict[str, Folder] = field(default_factory=dict)
    read_at: float = 0
    lock: threading.Lock = field(default_factory=threading.Lock)


# ---------- folders ----------


def _cache() -> _Folders:
    return tenant.state("outlook_folders", dict).setdefault(gdrive.current(), _Folders())


def forget() -> None:
    tenant.state("outlook_folders", dict).pop(gdrive.current(), None)


def _refused(e: Exception) -> bool:
    """Whether Outlook won't do this one thing, rather than being busy, down or signed out."""
    return not isinstance(e, SignedOut) and bool(re.search(r"API 4(?!01|29)\d\d\b", str(e)))


def _known_folder(name: str) -> str | None:
    try:
        return microsoft.get(f"/me/mailFolders/{name}", **{"$select": "id"})["id"]
    except gdrive.DriveError as e:
        # Not every mailbox has every one.
        if is_gone(e) or (name in OPTIONAL and _refused(e)):
            return None
        raise


def _under(path: str) -> Iterator[dict]:
    for page in _pages(path, **{"$top": 100, "$select": "id,displayName,parentFolderId,childFolderCount,totalItemCount"}):
        for f in page:
            # A saved search, which holds no mail of its own.
            if "mailSearchFolder" in (f.get("@odata.type") or ""):
                continue
            yield f
            if f.get("childFolderCount"):
                yield from _under(f"/me/mailFolders/{quote(f['id'], safe='')}/childFolders")


def _folders(fresh: bool = False) -> dict[str, Folder]:
    """Every folder, by id."""
    cache = _cache()
    with cache.lock:
        if cache.all and not fresh and time.monotonic() - cache.read_at < FOLDERS_KEPT:
            return cache.all
        if not cache.known:
            cache.known = {name: found for name in KNOWN if (found := _known_folder(name))}
            if "inbox" not in cache.known:
                cache.known = {}
                raise gdrive.DriveError("Outlook API 503: this mailbox isn't ready yet")
        listed = list(_under("/me/mailFolders"))
        there = {f["id"] for f in listed}
        for name in [n for n, folder in cache.known.items() if folder not in there]:
            # Deleted and made again, which gives it another id.
            if again := _known_folder(name):
                cache.known[name] = again
            else:
                del cache.known[name]
        kinds = {found: KNOWN[name] for name, found in cache.known.items()}
        found: dict[str, Folder] = {}
        for f in listed:
            above = found.get(f.get("parentFolderId") or "")
            kind = kinds.get(f["id"])
            if above and not kind and above.kind in NOT_READ:
                # A folder that was thrown away, with what's in it.
                kind = above.kind
            name = f.get("displayName") or "Folder"
            found[f["id"]] = Folder(f["id"], f"{above.name}/{name}" if above and not above.kind else name,
                                    f.get("parentFolderId") or "", kind, int(f.get("totalItemCount") or 0))
        cache.all, cache.read_at = found, time.monotonic()
        return found


def _folder_of(raw: dict) -> Folder:
    """The folder a message is in."""
    where = raw.get("parentFolderId") or ""
    return _folders().get(where) or _folders(fresh=_stale()).get(where) or Folder(where, "", "", None)


def _stale() -> bool:
    # A folder made since they were read. Not asked about again for each message in one that Outlook doesn't list.
    return time.monotonic() - _cache().read_at > 10


def _known(name: str) -> str:
    _folders()
    if not (found := _cache().known.get(name)):
        # Made by Outlook the first time something goes there. Asked again, in case it has been.
        found = _known_folder(name)
        if not found:
            raise gdrive.DriveError("Outlook API 404: This mailbox has no Archive folder yet. Archive one email in Outlook "
                                    "itself, then try again.")
        _cache().known[name] = found
    return found


def _labelled(fresh: bool = False) -> dict[str, str]:
    """The person's own folders, by what Harbour calls each. One that has been thrown away isn't among them."""
    return {f.label: f.id for f in _folders(fresh).values() if not f.kind}


# ---------- small helpers ----------


def _pages(path: str, **params) -> Iterator[list[dict]]:
    page = microsoft.get(path, **params)
    while True:
        yield page.get("value") or []
        if not (following := page.get("@odata.nextLink")):
            return
        page = microsoft.get(following)


def _list(path: str, limit: int, **params) -> list[dict]:
    found: list[dict] = []
    for page in _pages(path, **{"$top": min(MOST, limit), **params}):
        found += page
        if len(found) >= limit:
            break
    return found[:limit]


def _message_path(theirs: str) -> str:
    return f"/me/messages/{quote(theirs, safe='')}"


def _each[T, R](fn: Callable[[T], R], things: Iterable[T]) -> list[R]:
    """`fn` of each, a few at a time. Work in the background leaves one of the mailbox's places for someone waiting."""
    things = list(things)
    if len(things) < 2:
        return [fn(t) for t in things]
    with ThreadPoolExecutor(microsoft.AT_ONCE if someone_waits() else microsoft.AT_ONCE - 1) as pool:
        return list(pool.map(tenant.bound(fn), things))


def _stamp(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _when(value: str | None) -> datetime:
    try:
        at = datetime.fromisoformat(value or "")
        return at if at.tzinfo else at.replace(tzinfo=UTC)
    except ValueError:
        return datetime.fromtimestamp(0, UTC)


def _refs(raws: list[dict]) -> list[Ref]:
    """Messages by Harbour's ids, remembering what each stands for."""
    pairs, refs = {}, []
    for r in raws:
        # A list of changes may name a message and little else.
        thread = r.get("conversationId") or r["id"]
        ref = {"id": connected.short("message", r["id"]), "threadId": connected.short("thread", thread)}
        pairs[ref["id"]], pairs[ref["threadId"]] = r["id"], thread
        refs.append(ref)
    connected.remember(pairs.items())
    return refs


def _starred(raw: dict) -> bool:
    return (raw.get("flag") or {}).get("flagStatus") == "flagged"


def _me() -> str:
    return ((connected.get(gdrive.current()) or {}).get("email") or "").lower()


# ---------- a message in Harbour's shape ----------


def _person(who: dict | None) -> str:
    told = (who or {}).get("emailAddress") or {}
    address = re.sub(r"[\s<>]+", "", readable(told.get("address"))[:MAX_NAME])
    name = re.sub(r"[\x00-\x1f]+", " ", readable(told.get("name"))[:MAX_NAME]).strip()
    if not name or name == address:
        return address
    name = name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{name}" <{address}>'


def _one_line(value: str | None) -> str:
    return " ".join(readable(value)[:MAX_HEADER].split())


def _headers(raw: dict) -> list[dict]:
    people = {"To": "toRecipients", "Cc": "ccRecipients", "Bcc": "bccRecipients", "Reply-To": "replyTo"}
    found = {"From": _person(raw.get("from")), "Subject": readable(raw.get("subject"))[:MAX_SUBJECT],
             "Message-ID": _one_line(raw.get("internetMessageId")),
             **{name: ", ".join(filter(None, map(_person, (raw.get(key) or [])[:MOST_PEOPLE]))) for name, key in people.items()}}
    if raw.get("sentDateTime"):
        found["Date"] = format_datetime(_when(raw["sentDateTime"]))
    return [{"name": k, "value": v} for k, v in found.items() if v or k == "Subject"] + [
        {"name": h["name"][:MAX_NAME], "value": _one_line(h.get("value"))}
        for h in (raw.get("internetMessageHeaders") or [])[:MOST_HEADERS]
        if h.get("name") and h["name"].lower() not in OWN_HEADERS]


def _is_bulk(headers: list[dict]) -> bool:
    h = {x["name"].lower(): x["value"].lower() for x in headers}
    return "list-unsubscribe" in h or "list-id" in h or h.get("precedence") in ("bulk", "list")


def _labels(raw: dict, headers: list[dict]) -> list[str]:
    folder = _folder_of(raw)
    found = [folder.kind or folder.label]
    # Your own emails are known by where they are, and anywhere but the inbox by who they're from: one in the trash is
    # still yours. One to yourself is in both places, as two emails. Anyone can write your address as who an email is
    # from, but one that was delivered here says how it came.
    mine = (((raw.get("from") or {}).get("emailAddress") or {}).get("address") or "").lower() == _me() != ""
    if raw.get("isDraft") and "DRAFT" not in found:
        found.append("DRAFT")
    elif mine and folder.kind not in ("INBOX", "SENT", "DRAFT", "SPAM") and not any(h["name"].lower() == "received" for h in headers):
        found.append("SENT")
    if raw.get("isRead") is False:
        found.append("UNREAD")
    if _starred(raw):
        found.append("STARRED")
    if is_selling(readable(raw.get("subject"))[:MAX_SUBJECT], _is_bulk(headers)):
        found.append(PROMOTIONS)
    return found


def _data(content: bytes) -> dict:
    return {"size": len(content), "data": base64.urlsafe_b64encode(content).decode()}


def _file_parts(raw: dict, look: bool) -> tuple[list[dict], list[str]]:
    """The message's files, as parts to be fetched when wanted, numbered the same way each time, and the names of files
    it only links to. With `look`, also asked for when Outlook doesn't say there are any."""
    # Outlook doesn't count files marked as shown in the text, which some programs mark every file as.
    if not look and not raw.get("hasAttachments") and "cid:" not in ((raw.get("body") or {}).get("content") or "").lower():
        return [], []
    listed = [f for page in _pages(f"{_message_path(raw['id'])}/attachments", **{"$select": FILES}) for f in page]
    # A link to a file in OneDrive holds no file.
    links = [f for f in listed if "referenceAttachment" in (f.get("@odata.type") or "")]
    found = [f for f in listed if f not in links] if links else listed
    parts = []
    for n, f in enumerate(sorted(found, key=lambda f: f["id"]), 1):
        name = _one_line(f.get("name"))[:MAX_NAME] or "file"
        mime = _one_line(f.get("contentType"))[:MAX_NAME] or "application/octet-stream"
        if "itemAttachment" in (f.get("@odata.type") or ""):
            name, mime = name if name.lower().endswith(".eml") else f"{name}.eml", "message/rfc822"
        cid = _one_line(f.get("contentId"))
        shown = bool(cid and f.get("isInline"))
        parts.append({"partId": str(n), "mimeType": mime, "filename": name,
                      "headers": [{"name": "Content-Disposition", "value": "inline" if shown else "attachment"},
                                  *([{"name": "Content-ID", "value": f"<{cid.strip('<>')}>"}] if shown else [])],
                      "body": {"size": int(f.get("size") or 0), "attachmentId": f["id"]}})
    return parts, [_one_line(f.get("name"))[:MAX_NAME] or "a file" for f in links]


CALENDAR = re.compile(rb"^content-type:[ \t\r\n]{0,10}(?:text/calendar|application/ics)\b", re.IGNORECASE | re.MULTILINE)
ENCODED = re.compile(rb"^content-transfer-encoding:[ \t\r\n]{0,10}([\w-]{1,30})", re.IGNORECASE | re.MULTILINE)
PART_ENDS = re.compile(rb"\r?\n\r?\n")


def _calendar_in(whole: bytes) -> bytes | None:
    """The calendar file in an email. Found by looking for it, since reading a whole email made to be slow to read could
    take minutes."""
    for said in islice(CALENDAR.finditer(whole), MOST_CALENDARS):
        data = _part_at(whole, said.start())
        # And not just words that look like the start of one.
        if data and data.lstrip(b"\xef\xbb\xbf \t\r\n")[:15].upper() == b"BEGIN:VCALENDAR":
            return data
    return None


def _part_at(whole: bytes, said: int) -> bytes | None:
    """What a part of an email holds, by where one of its headers is."""
    line = whole.rfind(b"\n--", max(0, said - MAX_HEADER), said) + 1
    starts = PART_ENDS.search(whole, said, said + MAX_HEADER)
    if not starts:
        return None
    # The line that begins this part also ends it, unless the email is nothing else.
    boundary = whole[line:whole.find(b"\n", line)].strip() if line else b""
    ends = whole.find(b"\n" + boundary, starts.end()) if boundary else -1
    data = whole[starts.end():ends if ends >= 0 else None][:MAX_INVITATION]
    how = ENCODED.search(whole, line or max(0, said - MAX_HEADER), starts.start())
    match how[1].lower() if how else b"":
        case b"base64":
            data = b"".join(data.split())
            try:
                return base64.b64decode(data[:len(data) // 4 * 4])
            except binascii.Error:
                return None
        case b"quoted-printable":
            return quopri.decodestring(data)
    return data


def _invitation(raw: dict) -> list[dict]:
    """The calendar file an invitation came with, which Outlook only gives inside the whole email."""
    if "eventMessage" not in (raw.get("@odata.type") or ""):
        return []
    try:
        data = _calendar_in(microsoft.call("GET", f"{_message_path(raw['id'])}/$value", timeout=120).content)
    except SignedOut:
        raise
    except (gdrive.DriveError, requests.RequestException):
        # The email can still be read without its Yes and No.
        log.warning("outlook: couldn't get an invitation's calendar file", exc_info=True)
        return []
    return [{"partId": "", "mimeType": "text/calendar", "filename": "", "headers": [], "body": _data(data)}] if data else []


def _message(raw: dict, full: bool, look: bool = False, lenient: bool = False, note: str = "") -> dict:
    """A message in Gmail's shape. `look` for files Outlook doesn't mention. When its files can't be listed, a `lenient`
    reading says so in the email instead of failing. `note` is added to its end."""
    ref = _refs([raw])[0]
    headers = _headers(raw)
    payload: dict = {"mimeType": "multipart/mixed", "headers": headers}
    if full:
        body = raw.get("body") or {}
        html = (body.get("contentType") or "").lower() == "html"
        content = readable(body.get("content"))
        try:
            files, links = _file_parts(raw, look)
            notes = [f"This email links to a file in OneDrive, “{name}”. Open the email in Outlook to get it." for name in links[:20]]
        except SignedOut:
            raise
        except (gdrive.DriveError, requests.RequestException) as e:
            if not lenient or SLOW_DOWN.search(str(e)):
                raise
            log.warning("outlook: couldn't list a message's files", exc_info=True)
            files, notes = [], ["Harbour couldn’t get the list of files that came with this email. Look for them in Outlook."]
        for note in [*notes, *([note] if note else [])]:
            content += f"<p><i>[{escape(note)}]</i></p>" if html else f"\n\n[{note}]"
        words = {"partId": "0", "mimeType": "text/html" if html else "text/plain", "filename": "", "headers": [],
                 "body": _data(content.encode())}
        payload["parts"] = [words, *_invitation(raw), *files]
    return {**ref, "labelIds": _labels(raw, headers), "snippet": " ".join(readable(raw.get("bodyPreview")).split())[:300],
            "internalDate": str(int(_when(raw.get("receivedDateTime")).timestamp() * 1000)), "payload": payload}


# ---------- sending ----------


def _to(message: EmailMessage, name: str) -> list[dict]:
    return [{"emailAddress": {"address": a.addr_spec, **({"name": a.display_name} if a.display_name else {})}}
            for a in (message[name].addresses if message[name] else ())]


def _content(message: EmailMessage) -> dict:
    written = message.get_body(("html", "plain"))
    html = written is not None and written.get_content_type() == "text/html"
    return {"subject": str(message["Subject"] or ""),
            "body": {"contentType": "html" if html else "text", "content": written.get_content() if written else ""},
            "toRecipients": _to(message, "To"), "ccRecipients": _to(message, "Cc"), "bccRecipients": _to(message, "Bcc")}


def _files_of(message: EmailMessage) -> Iterator[dict]:
    for part in message.walk():
        if part.is_multipart() or part.get_content_disposition() not in ("attachment", "inline"):
            continue
        cid = (part["Content-ID"] or "").strip().strip("<>")
        yield {"name": part.get_filename() or "file", "contentType": part.get_content_type(),
               "data": part.get_payload(decode=True) or b"", "cid": cid if part.get_content_disposition() == "inline" else ""}


def _attach(draft: str, f: dict) -> None:
    about = {"name": f["name"], "contentType": f["contentType"], "isInline": bool(f["cid"]),
             **({"contentId": f["cid"]} if f["cid"] else {})}
    if len(f["data"]) >= LARGE_FILE:
        try:
            return _attach_large(draft, f["data"], about)
        except gdrive.DriveError as e:
            # Where exactly a file counts as large is Outlook's to say.
            if "LessThanMinimumSize" not in str(e):
                raise
    microsoft.call("POST", f"{_message_path(draft)}/attachments", once=True, timeout=120, json={
        "@odata.type": "#microsoft.graph.fileAttachment", **about, "contentBytes": base64.b64encode(f["data"]).decode()})


def _attach_large(draft: str, data: bytes, about: dict) -> None:
    session = microsoft.call("POST", f"{_message_path(draft)}/attachments/createUploadSession", once=True, json={
        "AttachmentItem": {"attachmentType": "file", "size": len(data), **about}}).json()
    url = session["uploadUrl"]
    if not url.startswith("https://"):
        raise gdrive.DriveError("Outlook API 500: it gave no safe address for the file")
    for start in range(0, len(data), PIECE):
        piece = data[start:start + PIECE]
        # The address is the way in by itself: Harbour's own sign-in isn't sent to it.
        reply = requests.put(url, data=piece, timeout=300, allow_redirects=False, headers={
            "Content-Type": "application/octet-stream",
            "Content-Range": f"bytes {start}-{start + len(piece) - 1}/{len(data)}"})
        if reply.status_code not in (200, 201, 202):
            raise gdrive.DriveError(f"Outlook API {reply.status_code}: it didn't take the file {about['name']}")


def _answers_invitation(message: EmailMessage) -> bool:
    return any(p.get_content_type() == "text/calendar" and not p.get_content_disposition() for p in message.walk())


def _write_draft(message: EmailMessage, answering: str | None) -> dict:
    """The email as a draft in Outlook, ready to go but for its files."""
    if _answers_invitation(message):
        # Only a whole email can carry one.
        return microsoft.call("POST", "/me/messages", once=True, headers={"Content-Type": "text/plain"},
                              data=base64.b64encode(message.as_bytes())).json()
    if not answering:
        return microsoft.call("POST", "/me/messages", once=True, json=_content(message)).json()
    # Outlook makes the reply, so that it joins the conversation for everyone in it. The words and people are ours.
    return microsoft.call("POST", f"{_message_path(answering)}/createReply", once=True, json={}).json()


def _prepare(draft: dict, message: EmailMessage, answering: str | None) -> dict:
    if _answers_invitation(message):
        return draft
    path = _message_path(draft["id"])
    if answering:
        # The pictures of the email it answers, whose text isn't sent.
        for page in _pages(f"{path}/attachments", **{"$select": "id"}):
            for f in page:
                microsoft.call("DELETE", f"{path}/attachments/{quote(f['id'], safe='')}")
        draft = {**draft, **microsoft.call("PATCH", path, json=_content(message)).json()}
    for f in _files_of(message):
        _attach(draft["id"], f)
    return draft


def _tidy(draft: str) -> None:
    """Put a draft that won't be sent in the trash, where the person can still find it."""
    try:
        microsoft.call("POST", f"{_message_path(draft)}/move", json={"destinationId": "deleteditems"})
    except (gdrive.DriveError, requests.RequestException):
        log.warning("outlook: couldn't put away an unsent draft")


def _about_this_one(e: Exception) -> bool:
    """Whether a failure may be the message's own, rather than the mailbox being busy, signed out or out of reach."""
    return not (isinstance(e, SignedOut | microsoft.SignInDown | requests.RequestException) or SLOW_DOWN.search(str(e)))


# Messages Outlook wouldn't give, and since when, for the search to ask for again.
WAITING = "mail_waiting_for"
WAIT_FOR = 2 * 24 * 3600
MOST_WAITING = 500


def _waiting() -> dict[str, float]:
    return json.loads(kv_get(gdrive.key(WAITING)) or "{}")


def _wait_for(ours: str) -> bool:
    """Ask for a message again at the next sync. False once that has gone on for long enough."""
    waiting = _waiting()
    since = waiting.setdefault(ours, time.time())
    if time.time() - since > WAIT_FOR or len(waiting) > MOST_WAITING:
        return False
    kv_set(gdrive.key(WAITING), json.dumps(waiting))
    return True


class Outlook(Mailbox):
    name = "Outlook"
    folders = True

    def can_act(self) -> bool:
        return {"mail.readwrite", "mail.send"} <= microsoft.scopes()

    def state(self) -> State:
        # The newest mail in the inbox and how many there are: anything arriving, leaving or being read shows in it.
        page = microsoft.get("/me/mailFolders/inbox/messages", **{
            "$top": 50, "$select": "id,isRead,flag", "$orderby": "receivedDateTime desc", "$count": "true"})
        seen = [page.get("@odata.count"), *((m["id"], m.get("isRead"), _starred(m)) for m in page.get("value") or [])]
        marker = hashlib.sha256(json.dumps(seen).encode()).hexdigest()[:32]
        folders = _cache().all or _folders()
        return State((connected.get(gdrive.current()) or {}).get("email") or "", marker,
                     sum(f.total for f in folders.values()) or None)

    def arrived(self, since: str) -> list[Ref]:
        # The marker doesn't say what was there before, but new mail is on top.
        return _refs(microsoft.get("/me/mailFolders/inbox/messages", **{
            "$top": 10, "$select": "id,conversationId", "$orderby": "receivedDateTime desc"}).get("value") or [])

    # ---------- reading ----------

    def message(self, message_id: str, headers: list[str] | None = None) -> dict | None:
        theirs = connected.theirs([message_id]).get(message_id)
        return self._read(theirs, headers is None) if theirs else None

    def _read(self, theirs: str, full: bool, many: bool = False) -> dict | None:
        try:
            return _message(microsoft.get(_message_path(theirs), **{"$select": FULL if full else HEADERS}), full,
                            look=not many, lenient=many)
        except gdrive.DriveError as e:
            # Deleted between being listed and being read.
            if is_gone(e):
                return None
            raise

    def messages(self, ids: list[str], headers: list[str] | None = None) -> Iterable[dict]:
        theirs = connected.theirs(ids)
        full = headers is None

        def one(ours: str) -> dict | Exception | None:
            try:
                return self._read(theirs[ours], full, many=True)
            except Exception as e:
                if not _about_this_one(e):
                    raise
                return e

        wanted = [i for i in ids if i in theirs]
        found = dict(zip(wanted, _each(one, wanted)))
        for ours, e in found.items():
            if isinstance(e, Exception):
                found[ours] = self._as_it_can(ours, theirs[ours], full, e)
        return [m for m in found.values() if m]

    def _as_it_can(self, ours: str, theirs: str, full: bool, why: Exception) -> dict | None:
        """What can be read of a message Outlook won't give. One such message would otherwise stop all the mail after it.
        Raises when it's the mailbox that isn't answering, so that nothing is passed over for that."""
        microsoft.get("/me/mailFolders/inbox/messages", **{"$select": FULL if full else HEADERS, "$top": 1})
        try:
            return self._read(theirs, full, many=True)
        except Exception as e:
            if not _about_this_one(e):
                raise
        log.warning("outlook: couldn't read a message: %s: %s", type(why).__name__, str(why)[:200])
        if not full or _wait_for(ours):
            return None
        # It has had its time. Found by its subject and who it's from is better than not at all.
        try:
            return self._read(theirs, False, many=True)
        except Exception as e:
            if not _about_this_one(e):
                raise
            return None

    def _conversation(self, thread_id: str, wanted: str) -> list[dict]:
        theirs = connected.theirs([thread_id]).get(thread_id)
        if not theirs:
            raise Gone("That email isn't there any more")
        # An apostrophe is doubled inside a filter.
        found = [m for page in _pages("/me/messages", **{
            "$filter": f"conversationId eq '{theirs.replace(chr(39), chr(39) * 2)}'", "$select": wanted, "$top": 50}) for m in page]
        if not found:
            raise Gone("That email isn't there any more")
        return sorted(found, key=lambda m: _when(m.get("receivedDateTime")))

    def conversation(self, thread_id: str, headers: list[str] | None = None, marks: bool = False) -> list[dict]:
        full = headers is None and not marks
        # The headers say which emails are really the person's own.
        found = self._conversation(thread_id, f"{MARKS},internetMessageHeaders" if marks else FULL if full else HEADERS)
        if not full:
            return [_message(m, False) for m in found]
        shown = found[-MOST_OPENED:]
        # Never fewer without a word.
        note = f"{len(found) - len(shown)} earlier emails in this conversation aren’t shown. Open it in Outlook to see them."
        return _each(lambda m: _message(m, True, look=True, lenient=True, note=note if len(shown) < len(found) and m is shown[0] else ""),
                     shown)

    def attachment(self, message_id: str, body: dict) -> bytes:
        if data := body.get("data"):
            return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
        theirs = connected.theirs([message_id]).get(message_id)
        if not theirs:
            raise Gone("That email isn't there any more")
        return microsoft.call("GET", f"{_message_path(theirs)}/attachments/{quote(body['attachmentId'], safe='')}/$value",
                              timeout=300).content

    def holds(self, thread_id: str) -> bool:
        # Harbour gave it its id, so it is known here or nowhere.
        return bool(connected.theirs([thread_id]))

    # ---------- the inbox ----------

    def listing(self, days: int, limit: int, older: int, kept: set[str]) -> Listing:
        start = _stamp(datetime.now(UTC) - timedelta(days=days))
        newest = {"$select": "id,conversationId,isRead,flag,hasAttachments,receivedDateTime", "$orderby": "receivedDateTime desc"}
        inbox = "/me/mailFolders/inbox/messages"
        recent = _list(inbox, limit, **newest, **{"$filter": f"receivedDateTime ge {start}"})
        before = _list(inbox, older, **newest, **{"$filter": f"receivedDateTime lt {start}"})
        past = _refs(before)
        recent += [raw for raw, ref in zip(before, past) if ref["threadId"] in kept]
        refs = _refs(recent)
        sent = _refs(_list("/me/mailFolders/sentitems/messages", limit, **newest, **{"$filter": f"receivedDateTime ge {start}"}))

        def those(test: Callable[[dict], bool]) -> set[str]:
            return {ref["id"] for raw, ref in zip(recent, refs) if test(raw)}

        return Listing(refs, those(lambda m: m.get("isRead") is False), those(_starred),
                       those(lambda m: bool(m.get("hasAttachments"))), past, sent)

    def _older(self, days: int) -> str:
        return (f"receivedDateTime lt {_stamp(datetime.now(UTC) - timedelta(days=days))} and isRead eq true "
                "and flag/flagStatus ne 'flagged'")

    def older_read_count(self, days: int) -> int:
        page = microsoft.get("/me/mailFolders/inbox/messages", **{
            "$filter": self._older(days), "$count": "true", "$top": 1, "$select": "id"})
        return int(page.get("@odata.count") or 0)

    def older_read(self, days: int) -> list[Ref]:
        found = _list("/me/mailFolders/inbox/messages", MOST_OLDER, **{
            "$filter": self._older(days), "$select": "id,conversationId,isRead,flag"})
        return _refs([m for m in found if m.get("isRead") and not _starred(m)])

    # ---------- finding ----------

    def find(self, q: str, place: Place, label: str | None, after: str | None, size: int) -> tuple[list[str], str | None]:
        wanted = query.read(q, self.name, gdrive.email_of() or "")
        if place == "starred":
            wanted.starred = True
        kinds = {"sent": {"SENT"}, "spam": {"SPAM"}, "trash": {"TRASH"}}.get(place)
        folder = None
        if label:
            folder = next((f for f in _folders().values() if f.label == label), None)
            if not folder:
                return [], None
        if after:
            try:
                kept = json.loads(after)
                following, seen = str(kept["next"]), [str(s) for s in kept["seen"]]
            except (ValueError, KeyError, TypeError) as e:
                raise LookupError("cursor") from e
            page = microsoft.get(following)
        else:
            where = ({"sent": "sentitems", "spam": "junkemail", "trash": "deleteditems"}.get(place) if kinds
                     else quote(folder.id, safe="") if folder else None)
            seen = []
            page = microsoft.get(f"/me/mailFolders/{where}/messages" if where else "/me/messages",
                                 **{"$select": MARKS, "$top": size, **_asked(wanted)})
        found: dict[str, str] = {}
        for turn in range(SEARCH_PAGES):
            for m in page.get("value") or []:
                kind = _folder_of(m).kind
                if (kind in kinds if kinds else folder or kind not in NOT_READ) and _fits(m, wanted):
                    ref = _refs([m])[0]["threadId"]
                    if ref[:9] not in seen:
                        found[ref] = ref
            following = page.get("@odata.nextLink")
            if not following or len(found) >= size or turn == SEARCH_PAGES - 1:
                break
            page = microsoft.get(following)
        # A conversation is shown once, where its newest match is.
        seen = [*seen, *(t[:9] for t in found)][-MOST_SEEN:]
        return list(found), json.dumps({"next": following, "seen": seen}) if following else None

    def labels(self) -> list[dict]:
        return [{"id": f.label, "name": f.name} for f in _folders(fresh=True).values() if not f.kind]

    # ---------- changing ----------

    def mark(self, ids: list[str], read: bool | None = None, starred: bool | None = None) -> None:
        change: dict = {} if read is None else {"isRead": read}
        if starred is not None:
            change["flag"] = {"flagStatus": "flagged" if starred else "notFlagged"}
        if change:
            _each(lambda theirs: _unless_gone(lambda: microsoft.call("PATCH", _message_path(theirs), json=change)),
                  connected.theirs(ids).values())

    def _places(self, ids: Iterable[str]) -> dict[str, tuple[str, str]]:
        """Where each message is now: its id in Outlook, and its folder's. One that has gone is left out."""
        theirs = connected.theirs(ids)

        def look(ours: str) -> tuple[str, tuple[str, str]] | None:
            raw = _unless_gone(lambda: microsoft.get(_message_path(theirs[ours]), **{"$select": "id,parentFolderId"}))
            return (ours, (theirs[ours], raw["parentFolderId"])) if raw else None

        return dict(p for p in _each(look, theirs) if p)

    def _move(self, going: dict[str, tuple[str, str]], to: dict[str, str]) -> dict[str, str]:
        """Move messages, each to its own folder of `to`. Returns the folder each was in."""
        was: dict[str, str] = {}
        failed: list[Exception] = []

        def one(ours: str) -> None:
            if failed:
                return
            theirs, before = going[ours]
            try:
                microsoft.call("POST", f"{_message_path(theirs)}/move", json={"destinationId": to[ours]})
            except Exception as e:
                # Where it is says what happened: the answer may have been lost after it moved, and "not found" may be about
                # the message or the folder.
                try:
                    at = self._places([ours]).get(ours)
                except Exception:
                    failed.append(e)
                    return
                if not at:
                    return
                if at[1] != to[ours]:
                    failed.append(_FolderGone("Outlook API 404: That folder isn't there any more") if is_gone(e) else e)
                    return
            was[ours] = before

        _each(one, going)
        if failed:
            if isinstance(failed[0], _FolderGone):
                # What is known of the folders is out of date.
                forget()
            raise PartlyMoved(was, failed[0])
        return was

    def _surely(self, attempt: Callable[[], dict[str, str]]) -> dict[str, str]:
        """Move messages, looking the folders up again if one turns out to have gone. What had moved by then isn't moved
        again, as it is no longer where the attempt looks."""
        try:
            return attempt()
        except PartlyMoved as e:
            if not isinstance(e.why, _FolderGone):
                raise
            try:
                return {**attempt(), **e.was}
            except PartlyMoved as again:
                raise PartlyMoved({**again.was, **e.was}, again.why) from again.why

    def move(self, ids: list[str], to: Literal["archive", "trash", "spam"]) -> dict[str, str]:
        def attempt() -> dict[str, str]:
            goal, inbox = _known(PLACES[to]), _known("inbox")
            # Archiving takes mail out of the inbox. What has been filed somewhere since the page was read stays there.
            going = {i: p for i, p in self._places(ids).items() if p[1] != goal and (to != "archive" or p[1] == inbox)}
            return self._move(going, dict.fromkeys(going, goal))

        return self._surely(attempt)

    def put_back(self, moved: list[str], away: str | None, inbox: list[str], was: dict[str, str]) -> set[str]:
        there: set[str] = set()

        # Only what the move took, and only while it is still where the move put it.
        def attempt() -> dict[str, str]:
            folders = _folders(fresh=True)
            # Its own folder may have been thrown away since, with the email in it.
            put = _known(PLACES[away or "archive"]) if away in (None, *PLACES) else next(
                (f.id for f in folders.values() if f.label == away), None)
            trash = _known("deleteditems")

            def back(ours: str) -> str:
                # A folder thrown away since is still there, in the trash, and what is in it goes when that is emptied.
                folder = folders.get(was[ours])
                return folder.id if folder and (folder.kind != "TRASH" or folder.id == trash) else _known("inbox")

            places = self._places(i for i in {*moved, *inbox} if i in was)
            to = {i: back(i) for i in places}
            # Put back already, by an earlier try or by hand.
            there.update(i for i, p in places.items() if p[1] == to[i])
            going = {i: p for i, p in places.items() if p[1] == put != to[i]}
            return self._move(going, to)

        if not was:
            return there
        try:
            return there | set(self._surely(attempt))
        except PartlyMoved as e:
            raise e.why from e

    def to_inbox(self, messages: list[dict]) -> list[str]:
        labels = {m["id"]: set(m.get("labelIds") or []) for m in messages}
        # Your own replies never sat in the inbox.
        back = [i for i, have in labels.items() if not {"SENT", "DRAFT"} & have] or list(labels)
        to = {i: _known("inbox") for i in back}
        to |= {i: _known("sentitems") for i, have in labels.items() if i not in to and AWAY & have and "SENT" in have}
        going = {i: p for i, p in self._places(to).items() if p[1] != to[i]}
        try:
            self._move(going, to)
        except PartlyMoved as e:
            raise e.why from e
        return back

    def label(self, ids: list[str], add: list[str], remove: list[str]) -> dict[str, str]:
        # Looked up afresh, since a folder thrown away a moment ago would take the email with it.
        by_label = _labelled(fresh=True)
        if add:
            goal = by_label.get(add[-1])
            if not goal:
                raise gdrive.DriveError("Outlook API 404: That folder isn't there any more")
            leaving = None
        else:
            # Taken out of a folder, and put in none.
            goal, leaving = _known("archive"), {by_label.get(x) for x in remove}
        stay = {f.id for f in _folders().values() if f.kind in ("SENT", "DRAFT")}
        going = {i: p for i, p in self._places(ids).items()
                 if p[1] != goal and p[1] not in stay and (leaving is None or p[1] in leaving)}
        return self._move(going, dict.fromkeys(going, goal))

    def send(self, message: EmailMessage, thread_id: str | None = None, answering: str | None = None,
             small: bool = False) -> dict:
        # Written as a draft and then sent, since only that says which email it became. Nothing goes until the last step.
        theirs = None
        if answering and not (theirs := connected.theirs([answering]).get(answering)):
            raise Gone("That email isn't there any more")
        draft = None
        try:
            draft = _write_draft(message, theirs)
            draft = _prepare(draft, message, theirs)
            microsoft.token()
        except Exception as e:
            if draft:
                _tidy(draft["id"])
            if isinstance(e, requests.RequestException):
                raise gdrive.DriveError("Outlook API 503: couldn't reach Outlook, so the email wasn't sent") from e
            raise
        sent = _refs([draft])[0]
        try:
            microsoft.call("POST", f"{_message_path(draft['id'])}/send", once=True, timeout=120)
        except requests.RequestException as e:
            raise MaybeSent(str(e)) from e
        except gdrive.DriveError as e:
            if re.search(r"API 5\d\d\b", str(e)) and not isinstance(e, microsoft.SignInDown):
                raise MaybeSent(str(e)) from e
            _tidy(draft["id"])
            raise
        return sent

    # ---------- the search index ----------

    def _to_read(self, left_out: set[str]) -> list[Folder]:
        """The folders whose mail is worth finding in a search."""
        return [f for f in _folders(fresh=True).values() if f.kind not in NOT_READ and f.label not in left_out]

    def _since(self, link: str) -> tuple[list[dict], set[str], str]:
        """What a folder's list of changes says: the messages in it that are new or changed, those that left, and where to
        carry on from."""
        there: dict[str, dict] = {}
        gone: set[str] = set()
        page = microsoft.get(link, prefer=("odata.maxpagesize=500",))
        while True:
            for m in page.get("value") or []:
                if "@removed" in m:
                    gone.add(m["id"])
                    there.pop(m["id"], None)
                else:
                    gone.discard(m["id"])
                    there[m["id"]] = m
            if done := page.get("@odata.deltaLink"):
                return list(there.values()), gone, done
            if not (following := page.get("@odata.nextLink")):
                raise gdrive.DriveError("Outlook API 500: it stopped before all the mail was listed")
            page = microsoft.get(following, prefer=("odata.maxpagesize=500",))

    def _all_in(self, folder: Folder) -> tuple[list[dict], str] | None:
        """Everything in a folder, and where its changes carry on from. None for a folder that has gone."""
        try:
            there, _, link = self._since(f"/me/mailFolders/{quote(folder.id, safe='')}/messages/delta"
                                         "?$select=id,conversationId,receivedDateTime&$orderby=receivedDateTime%20desc")
        except gdrive.DriveError as e:
            if is_gone(e):
                return None
            raise
        return there, link

    def scan(self, state: State, left_out: set[str]) -> Iterator[Page]:
        # Everything is listed before any of it is read, which takes minutes, not hours, so the lists don't go stale.
        # What happens meanwhile is told by `changes`, which carries on from each list's own end.
        links: dict[str, str] = {}
        every: list[dict] = []
        folders = self._to_read(left_out)
        for folder, found in zip(folders, _each(self._all_in, folders)):
            if found:
                every += found[0]
                links[folder.id] = found[1]
        every.sort(key=lambda m: m.get("receivedDateTime") or "", reverse=True)
        for start in range(0, len(every), 500):
            yield Page([r["id"] for r in _refs(every[start:start + 500])])
        yield Page([], marker=json.dumps(links))

    def changes(self, since: str, left_out: set[str]) -> Changes:
        try:
            links = dict(json.loads(since))
        except (ValueError, TypeError) as e:
            raise TooOld from e
        folders = {f.id: f for f in self._to_read(left_out)}
        if set(links) - set(folders):
            # A folder has gone, or been left out, and its list with it.
            raise TooOld
        there: list[dict] = []
        gone: set[str] = set()

        def look(folder: Folder) -> tuple[list[dict], set[str], str] | None:
            if folder.id not in links:
                found = self._all_in(folder)
                return (found[0], set(), found[1]) if found else None
            try:
                return self._since(links[folder.id])
            except gdrive.DriveError as e:
                # However it's worded, a marker it won't take is of no more use.
                if START_AGAIN.search(str(e)) or is_gone(e) or re.search(r"API 400\b", str(e)):
                    raise TooOld from e
                raise

        following: dict[str, str] = {}
        for folder, found in zip(folders.values(), _each(look, folders.values())):
            if found:
                there += found[0]
                gone |= found[1]
                following[folder.id] = found[2]
        # Mail that left and came back may only be told of as gone. What is stored is looked at below, by its place.
        strangers = {connected.short("message", g): g for g in gone}
        for i in _stored(set(strangers)) | {connected.short("message", m["id"]) for m in there}:
            strangers.pop(i, None)
        if len(strangers) > MOST_STRANGERS:
            # Listing everything again is quicker, and only what isn't here yet is read.
            raise TooOld

        def seek(theirs: str, otherwise: dict | None = None) -> dict | None:
            """Where a message is. None for one that has gone, and `otherwise` for one Outlook won't tell of."""
            try:
                return microsoft.get(_message_path(theirs), **{"$select": "id,conversationId,parentFolderId,receivedDateTime"})
            except Exception as e:
                if not _about_this_one(e) or re.search(r"API 50[234]\b", str(e)):
                    raise
                return None if is_gone(e) else otherwise

        for raw in _each(seek, strangers.values()):
            if raw and raw.get("parentFolderId") in folders:
                there.append(raw)
        # Read or starred mail is told of too, and what is stored of it hasn't changed.
        ids = {connected.short("message", m["id"]): m for m in there}
        stored = _stored({*ids, *(connected.short("message", g) for g in gone)})
        fresh = {i: m for i, m in ids.items() if i not in stored}
        _refs(list(fresh.values()))
        found = Changes(dict.fromkeys(fresh, True), json.dumps(following))
        if waiting := _waiting():
            # Those that have come since, or gone, need no more asking, and nor do those given up on.
            theirs, have = connected.theirs(waiting), _stored(set(waiting))
            old = time.time() - 2 * abs(WAIT_FOR)
            asked = [i for i, at in waiting.items() if i in theirs and i not in have and at > old]
            still = {i for i, raw in zip(asked, _each(lambda i: seek(theirs[i], otherwise={}), asked))
                     if raw is not None and raw.get("parentFolderId", next(iter(folders), "")) in folders}
            waiting = {i: at for i, at in waiting.items() if i in still}
            kv_set(gdrive.key(WAITING), json.dumps(waiting) if waiting else None)
            found.wanted.update(dict.fromkeys(waiting, True))
        # Moved mail leaves one folder and arrives in another, perhaps after that one was looked at: ask before dropping it.
        left = [i for i in {connected.short("message", g) for g in gone} - set(ids) if i in stored]
        places = self._places(left)
        found.wanted.update({i: False for i in left if i not in places or places[i][1] not in folders})
        return found

    def ids_in(self, label_id: str) -> set[str]:
        folder = next((f for f in _folders().values() if f.label == label_id), None)
        if not folder:
            return set()
        path = f"/me/mailFolders/{quote(folder.id, safe='')}/messages"
        return {connected.short("message", m["id"]) for page in _pages(path, **{"$select": "id", "$top": MOST}) for m in page}

    # ---------- the rest ----------

    def link(self, thread_id: str, address: str) -> str:
        return connected.link(thread_id)

    def explain(self, message: str) -> dict:
        def said(text: str, reconnect: bool = False) -> dict:
            return {"text": text, "link": None, "reconnect": reconnect}

        if connected.SIGNED_OUT.search(message):
            return said(message, reconnect=True)
        if SLOW_DOWN.search(message):
            return said("Outlook asked Harbour to slow down. It carries on by itself in a few minutes, from where it got to.")
        if re.search(r"API 403\b", message):
            return said("Outlook didn't let Harbour do that. Sign in again and allow everything it asks for.", reconnect=True)
        if gdrive.UNREACHABLE.search(message) or re.search(r"API 50\d\b", message):
            return said("Couldn't reach Outlook. Harbour tries again by itself in a few minutes.")
        return said(gdrive.plain(message))


def _unless_gone[R](fn: Callable[[], R]) -> R | None:
    """Whatever `fn` answers, or None when the message it's about isn't there any more."""
    try:
        return fn()
    except gdrive.DriveError as e:
        if isinstance(e, SignedOut) or not is_gone(e):
            raise
        return None


def _stored(ids: set[str]) -> set[str]:
    with connect() as c:
        return {r["id"] for r in c.execute(
            "SELECT id FROM gmail_messages WHERE account = ? AND id IN (SELECT value FROM json_each(?))",
            (gdrive.current(), json.dumps(list(ids))))}


# ---------- searching ----------

PLAIN = re.compile(r"\w+")
OPERATORS = {"AND", "OR", "NOT", "NEAR", "ONEAR", "WORDS", "XRANK"}


def _term(value: str) -> str:
    """A word or phrase for Outlook to look for as it is, whatever it means in its search language."""
    value = re.sub(r'["\\]+', " ", value).strip()
    return value if PLAIN.fullmatch(value) and value not in OPERATORS else f'\\"{value}\\"'


def _asked(q: query.Query) -> dict[str, str]:
    """The search as Graph takes it. It can't look for words and sort by marks at once, so with words `_fits` does that."""
    if q.text:
        terms = [*map(_term, q.words), *(f"from:{_term(v)}" for v in q.sender), *(f"to:{_term(v)}" for v in q.to),
                 *(f"subject:{_term(v)}" for v in q.subject)]
        if q.files:
            terms.append("hasAttachments:true")
        # A day more at each end, as its days may begin at another hour than the person's. `_fits` is exact.
        if q.after:
            terms.append(f"received>={q.after - timedelta(days=1):%Y-%m-%d}")
        if q.before:
            terms.append(f"received<={q.before + timedelta(days=1):%Y-%m-%d}")
        return {"$search": f'"{" AND ".join(terms)}"'}
    # What it's sorted by has to come first among what it's filtered by.
    tests = [f"receivedDateTime ge {_stamp(q.after) if q.after else '1900-01-01T00:00:00Z'}"]
    if q.before:
        tests.append(f"receivedDateTime lt {_stamp(q.before)}")
    if q.starred:
        tests.append("flag/flagStatus eq 'flagged'")
    if q.read is not None:
        tests.append(f"isRead eq {str(q.read).lower()}")
    if q.files:
        tests.append("hasAttachments eq true")
    return {"$filter": " and ".join(tests), "$orderby": "receivedDateTime desc"}


def _fits(raw: dict, q: query.Query) -> bool:
    at = _when(raw.get("receivedDateTime"))
    return ((q.read is None or raw.get("isRead") == q.read) and (not q.starred or _starred(raw))
            and (not q.files or bool(raw.get("hasAttachments")))
            and (not q.after or at >= q.after) and (not q.before or at < q.before))


mailbox = Outlook()
