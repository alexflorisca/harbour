"""Gmail. The only place that knows Gmail's addresses, its search language and its labels."""

import base64
import json
import logging
import re
import time
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Literal
from urllib.parse import quote
from uuid import uuid4

from .. import tenant
from ..db import kv_get, kv_set
from ..importers import gdrive
from ..receipt_text import RECEIPT_PHRASES, SUBJECT_WORDS
from . import gmail_push
from .base import AWAY, PROMOTIONS, Changes, Gone, Listing, Mailbox, Page, Place, Ref, State, TooOld, is_gone
from .pace import Pace, someone_waits

log = logging.getLogger(__name__)

API = "https://gmail.googleapis.com/gmail/v1/users/me"
UPLOAD = API.replace("/gmail/v1/", "/upload/gmail/v1/") + "/messages/send"
FETCH_THREADS = 4
# Social mail would bury the mail worth finding; spam, trash and drafts aren't wanted at all.
SKIP_LABELS = {"SPAM", "TRASH", "DRAFT", "CATEGORY_SOCIAL"}
# So would promotions, but Gmail puts receipts and tickets among them too. Only those are kept (see
# gmail_index._only_selling).
_WANTED = "-in:spam -in:trash -in:drafts -category:social"
QUERY = f"{_WANTED} -category:promotions"
PROMOTIONS_QUERY = f"{_WANTED} category:promotions"
# Gmail lists the emails with any of a receipt's words, so the rest needn't be read to be ruled out.
RECEIPTS_QUERY = (f"{PROMOTIONS_QUERY} (subject:({' OR '.join(SUBJECT_WORDS)}) OR "
                  + " OR ".join(f'"{p}"' for p in RECEIPT_PHRASES) + ")")
# Raise when what is kept from Promotions changes, so what is there already is gone through again once.
PROMOTIONS_VERSION = "1"
# What to add to a search for each place. Gmail leaves spam and trash out unless asked for them.
PLACES = {"all": "", "starred": "is:starred", "sent": "in:sent", "spam": "in:spam", "trash": "in:trash"}
# Gmail charges 5 quota units per message read and the project allows 6,000 a minute, but in practice it refuses
# full-message reads after about 185 a minute. 12 units a second is about 145 reads a minute.
UNITS_PER_SECOND = 12
COST = {"messages": 5, "history": 2, "profile": 1, "labels": 1}
SLOW_DOWN = re.compile(r"API (429|50\d)\b|rate ?limit|quota exceeded|too many concurrent", re.IGNORECASE)
# Refused for now, which is certain not to have been done. A server error may have been.
REFUSED = re.compile(r"API 429\b|rate ?limit|quota exceeded|too many concurrent", re.IGNORECASE)

_pace = Pace(UNITS_PER_SECOND)


# ---------- talking to Gmail ----------


def _get(path: str, **params) -> dict:
    """GET from the Gmail API, waiting and retrying when Gmail says to slow down."""
    # Quotas are counted per minute, so after being told to slow down the waits grow to a full minute. Someone looking at
    # a blank page is told that it can't be read well before that, and after one more try when Gmail itself is out of order.
    first = someone_waits()
    waits = [2, 5, 15] if first else [2, 5, 15, 30, 60, 60, 60]
    for attempt in range(len(waits) + 1):
        if first and attempt:
            time.sleep(waits[attempt - 1])
        _pace.wait(COST.get(path.strip("/").split("/")[0], 5), first)
        try:
            reply = gdrive.call("GET", API + path, params=params, timeout=60).json()
            _pace.went_well()
            return reply
        except gdrive.NotConnected:
            raise
        except gdrive.DriveError as e:
            if attempt == len(waits) or not SLOW_DOWN.search(str(e)) or (first and attempt and not REFUSED.search(str(e))):
                raise
            _pace.slow_down(waits[attempt])
            log.info("gmail: asked to slow down; now %.0f units a second", _pace.per_second)
    raise AssertionError("unreachable")


def write(units: int, send):
    """Make a change in Gmail by calling `send`, when it's its turn, and again if Gmail says to slow down. Anything else
    that goes wrong is left to the caller, as sending an email twice is worse than saying it may not have gone."""
    waits = [2, 5, 15]
    for attempt in range(len(waits) + 1):
        if attempt:
            time.sleep(waits[attempt - 1])
        _pace.wait(units, first=someone_waits())
        try:
            return send()
        except gdrive.NotConnected:
            raise
        except gdrive.DriveError as e:
            if attempt == len(waits) or not REFUSED.search(str(e)):
                raise
            _pace.slow_down(waits[attempt])
            log.info("gmail: asked to slow down; now %.0f units a second", _pace.per_second)
    raise AssertionError("unreachable")


def _post(path: str, body: dict) -> dict:
    reply = write(50 if "batch" in path else 25, lambda: gdrive.call("POST", API + path, json=body, timeout=60))
    return reply.json() if reply.content else {}


def send_large(message: bytes, thread_id: str | None = None) -> dict:
    """Send a message that may carry files: the ordinary call takes only a few megabytes."""
    boundary = f"harbour-{uuid4().hex}"
    body = b"".join([
        f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode(),
        json.dumps({"threadId": thread_id} if thread_id else {}).encode(),
        f"\r\n--{boundary}\r\nContent-Type: message/rfc822\r\n\r\n".encode(), message,
        f"\r\n--{boundary}--\r\n".encode(),
    ])
    return write(100, lambda: gdrive.call(
        "POST", UPLOAD, params={"uploadType": "multipart"}, data=body, timeout=300,
        headers={"Content-Type": f'multipart/related; boundary="{boundary}"'})).json()


# ---------- small helpers ----------


def watch(topic: str) -> datetime:
    """Have Gmail put a notice in this topic whenever something happens in the inbox. Returns when it will stop."""
    said = _post("/watch", {"topicName": topic, "labelIds": ["INBOX"], "labelFilterBehavior": "INCLUDE"})
    return datetime.fromtimestamp(int(said["expiration"]) / 1000, UTC)


def unwatch() -> None:
    _post("/stop", {})


def _pages(path: str, key: str, **params) -> Iterator[list[dict]]:
    token = None
    while True:
        page = _get(path, **params, **({"pageToken": token} if token else {}))
        yield page.get(key) or []
        token = page.get("nextPageToken")
        if not token:
            return


def _list(q: str, limit: int) -> list[Ref]:
    """Messages matching a Gmail search, newest first, as {id, threadId}."""
    found: list[Ref] = []
    token = None
    while len(found) < limit:
        page = _get("/messages", q=q, maxResults=min(500, limit - len(found)), **({"pageToken": token} if token else {}))
        found.extend(page.get("messages") or [])
        token = page.get("nextPageToken")
        if not token:
            break
    return found[:limit]


def _estimate(q: str) -> int:
    return int(_get("/messages", q=q, maxResults=1).get("resultSizeEstimate") or 0)


def _modify(ids: list[str], add: list[str] | None = None, remove: list[str] | None = None) -> None:
    for start in range(0, len(ids), 1000):
        _post("/messages/batchModify", {"ids": ids[start:start + 1000], "addLabelIds": add or [],
                                        "removeLabelIds": remove or []})


def _older_read(days: int) -> str:
    # Starred mail is being kept, so it isn't part of it.
    return f"in:inbox is:read -is:starred older_than:{days}d"


def _ids(q: str) -> Iterator[list[str]]:
    for page in _pages("/messages", "messages", q=q, maxResults=500):
        yield [m["id"] for m in page]


def with_files() -> Iterator[list[str]]:
    """The ids of the mail with attachments among what is read for search, a page at a time."""
    return _ids(f"has:attachment {QUERY}")


def thread_of(link: str) -> str | None:
    """The conversation in a link to Gmail."""
    return link.rsplit("/", 1)[1] if link.startswith("https://mail.google.com/") else None


class Gmail(Mailbox):
    name = "Gmail"

    def can_act(self) -> bool:
        # A newer permission than reading.
        return gdrive.GMAIL_MODIFY_SCOPE in gdrive.granted_scopes()

    def state(self) -> State:
        # One quota unit. How Gmail can tell instead is in gmail_push.
        profile = _get("/profile")
        return State(profile.get("emailAddress") or "", str(profile.get("historyId") or ""), profile.get("messagesTotal"))

    def tells(self) -> bool:
        return gmail_push.working()

    def arrived(self, since: str) -> list[Ref]:
        # Unlike a search, which can take some seconds to know of new mail, this has it at once.
        try:
            pages = list(_pages("/history", "history", startHistoryId=since, historyTypes="messageAdded", labelId="INBOX",
                                maxResults=500))
        except gdrive.DriveError as e:
            if is_gone(e):
                return []  # too long ago for Gmail to say
            raise
        came = [a["message"] for page in pages for h in page for a in h.get("messagesAdded") or []]
        return [{"id": m["id"], "threadId": m["threadId"]} for m in reversed(came) if "INBOX" in (m.get("labelIds") or [])]

    # ---------- reading ----------

    def message(self, message_id: str, headers: list[str] | None = None) -> dict | None:
        wanted = ({"format": "full", "fields": "id,threadId,labelIds,internalDate,snippet,payload"} if headers is None else
                  {"format": "metadata", "metadataHeaders": headers,
                   "fields": "id,threadId,labelIds,internalDate,snippet,payload/headers"})
        try:
            return _get(f"/messages/{message_id}", **wanted)
        except gdrive.DriveError as e:
            # Deleted between being listed and being read.
            if is_gone(e):
                return None
            raise

    def messages(self, ids: list[str], headers: list[str] | None = None) -> Iterable[dict]:
        with ThreadPoolExecutor(FETCH_THREADS) as pool:
            return [m for m in pool.map(tenant.bound(lambda i: self.message(i, headers)), ids) if m]

    def conversation(self, thread_id: str, headers: list[str] | None = None, marks: bool = False) -> list[dict]:
        wanted = ({"format": "minimal"} if marks else {"format": "full"} if headers is None else
                  {"format": "metadata", "metadataHeaders": headers})
        try:
            return _get(f"/threads/{thread_id}", **wanted).get("messages") or []
        except gdrive.DriveError as e:
            if is_gone(e):
                raise Gone(str(e)) from e
            raise

    def attachment(self, message_id: str, body: dict) -> bytes:
        data = body.get("data") or _get(f"/messages/{message_id}/attachments/{body['attachmentId']}")["data"]
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))

    def holds(self, thread_id: str) -> bool:
        try:
            _get(f"/threads/{thread_id}", format="minimal", fields="id")
        except gdrive.DriveError as e:
            # Gmail answers 400 to an id that can't be one of its own.
            if is_gone(e) or re.search(r"\bAPI 400\b", str(e)):
                return False
            raise
        return True

    # ---------- the inbox ----------

    def listing(self, days: int, limit: int, older: int, kept: set[str]) -> Listing:
        window, before = f"newer_than:{days}d", f"older_than:{days}d"
        inbox = _list(f"in:inbox {window}", limit)
        unread = {m["id"] for m in _list(f"in:inbox is:unread {window}", limit)}
        starred = {m["id"] for m in _list(f"in:inbox is:starred {window}", limit)}
        attached = {m["id"] for m in _list(f"in:inbox has:attachment {window}", limit)}
        past = _list(f"in:inbox {before}", older)
        if old := [m for m in past if m["threadId"] in kept]:
            inbox += old
            unread |= {m["id"] for m in _list(f"in:inbox is:unread {before}", older)}
            starred |= {m["id"] for m in _list(f"in:inbox is:starred {before}", older)}
        return Listing(inbox, unread, starred, attached, past, _list(f"in:sent {window}", limit))

    def older_read_count(self, days: int) -> int:
        return _estimate(_older_read(days))

    def older_read(self, days: int) -> list[Ref]:
        return _list(_older_read(days), 20_000)

    # ---------- finding ----------

    def find(self, q: str, place: Place, label: str | None, after: str | None, size: int) -> tuple[list[str], str | None]:
        params: dict = {"q": f"{q} {PLACES[place]}".strip(), "maxResults": size}
        if label:
            params["labelIds"] = label
        if place in ("spam", "trash"):
            params["includeSpamTrash"] = "true"
        if after:
            params["pageToken"] = after
        page = _get("/threads", **params)
        return [t["id"] for t in page.get("threads") or []], page.get("nextPageToken")

    def labels(self) -> list[dict]:
        return [{"id": lb["id"], "name": lb["name"]} for lb in _get("/labels").get("labels") or [] if lb.get("type") == "user"]

    # ---------- changing ----------

    def mark(self, ids: list[str], read: bool | None = None, starred: bool | None = None) -> None:
        add = [label for label, on in (("UNREAD", read is False), ("STARRED", starred is True)) if on]
        remove = [label for label, on in (("UNREAD", read is True), ("STARRED", starred is False)) if on]
        _modify(ids, add, remove)

    def move(self, ids: list[str], to: Literal["archive", "trash", "spam"]) -> dict[str, str]:
        # Taking a label off and putting it back undoes exactly this, so there's nothing to remember.
        _modify(ids, add=[] if to == "archive" else [to.upper()], remove=["INBOX"])
        return {}

    def put_back(self, moved: list[str], away: str | None, inbox: list[str], was: dict[str, str]) -> None:
        if away:
            _modify(moved, remove=[away.upper()])
        _modify(inbox, add=["INBOX"])

    def to_inbox(self, messages: list[dict]) -> list[str]:
        away = [m["id"] for m in messages if AWAY & set(m.get("labelIds") or [])]
        if away:
            _modify(away, remove=sorted(AWAY))
        # Your own replies never sat in the inbox.
        received = [m["id"] for m in messages if not {"SENT", "DRAFT"} & set(m.get("labelIds") or [])]
        back = received or [m["id"] for m in messages]
        _modify(back, add=["INBOX"])
        return back

    def label(self, ids: list[str], add: list[str], remove: list[str]) -> dict[str, str]:
        _modify(ids, add, remove)
        return {}

    def send(self, message: EmailMessage, thread_id: str | None = None, answering: str | None = None,
             small: bool = False) -> dict:
        if not small:
            return send_large(message.as_bytes(), thread_id)
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
        return _post("/messages/send", {"raw": raw, **({"threadId": thread_id} if thread_id else {})})

    # ---------- the search index ----------

    def _under(self, left_out: set[str]) -> set[str]:
        """The ids of the mail under some labels. Listing a label's mail is cheap; reading each message to find its
        labels is what Gmail limits."""
        return set().union(*(self.ids_in(label) for label in left_out))

    def scan(self, state: State, left_out: set[str]) -> Iterator[Page]:
        excluded = self._under(left_out)
        for ids in _ids(QUERY):
            yield Page([i for i in ids if i not in excluded])
        yield from self._promotions(excluded)
        # What happened during the scan is told again by `changes`.
        yield Page([], marker=state.marker)

    def never_read(self, left_out: set[str]) -> Iterator[Page]:
        # Read before receipts among promotions were kept.
        if kv_get(gdrive.key("gmail_promotions")) != PROMOTIONS_VERSION:
            yield from self._promotions(self._under(left_out))

    def _promotions(self, excluded: set[str]) -> Iterator[Page]:
        """The receipts among Gmail's Promotions to read, then everything there, of which those read before stay."""
        for ids in _ids(RECEIPTS_QUERY):
            yield Page([i for i in ids if i not in excluded])
        for ids in _ids(PROMOTIONS_QUERY):
            yield Page([i for i in ids if i not in excluded], read=False)
        kv_set(gdrive.key("gmail_promotions"), PROMOTIONS_VERSION)

    def changes(self, since: str, left_out: set[str]) -> Changes:
        # Each message's last word, in the order Gmail gives them: read it, or drop it. History already carries a new
        # message's labels, so mail arriving in spam or social is never read, and mail moved there is dropped without
        # reading it again; reads are what Gmail limits. Promotions are read, since only their words say which to keep.
        skip = SKIP_LABELS | left_out
        found = Changes(marker=since)
        token = None
        while True:
            try:
                page = _get("/history", startHistoryId=since, maxResults=500, **({"pageToken": token} if token else {}))
            except gdrive.DriveError as e:
                # Gmail keeps about a week of history; after a longer gap only a full scan catches up.
                if is_gone(e):
                    raise TooOld from e
                raise
            found.marker = str(page.get("historyId", found.marker))
            for h in page.get("history") or []:
                _apply(h, skip, found.wanted)
            token = page.get("nextPageToken")
            if not token:
                return found

    def ids_in(self, label_id: str) -> set[str]:
        return {m["id"] for page in _pages("/messages", "messages", labelIds=label_id, maxResults=500) for m in page}

    # ---------- the rest ----------

    def link(self, thread_id: str, address: str) -> str:
        # In the account it came from even when several are signed in.
        who = f"?authuser={quote(address)}" if address else ""
        return f"https://mail.google.com/mail/{who}#all/{thread_id}"

    def explain(self, message: str) -> dict:
        if SLOW_DOWN.search(message):
            return {"text": "Gmail asked Harbour to slow down. It carries on by itself in a few minutes, from where it "
                            "got to.", "link": None, "reconnect": False}
        return gdrive.explain(message, "Gmail")


def _apply(h: dict, skip: set[str], wanted: dict[str, bool]) -> None:
    """What one entry of Gmail's history says about each message in it."""
    def labels(change: dict) -> set[str]:
        return set(change.get("labelIds") or [])

    for a in h.get("messagesAdded") or []:
        wanted[a["message"]["id"]] = not labels(a["message"]) & skip
    for d in h.get("messagesDeleted") or []:
        wanted[d["message"]["id"]] = False
    for change in h.get("labelsAdded") or []:
        if labels(change) & skip:
            wanted[change["message"]["id"]] = False
        elif PROMOTIONS in labels(change):
            wanted[change["message"]["id"]] = True
    for change in h.get("labelsRemoved") or []:
        # Out of spam or promotions; read it, and upsert drops it if another skipped label remains.
        if labels(change) & (skip | {PROMOTIONS}):
            wanted[change["message"]["id"]] = True


mailbox = Gmail()
