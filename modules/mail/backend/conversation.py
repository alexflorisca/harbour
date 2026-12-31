"""Reading one conversation, and answering it, without leaving Harbour."""

import re
from email.headerregistry import Address
from email.message import EmailMessage

from app import gmail_attachments, gmail_index, mailboxes
from app.addresses import getaddresses, parseaddr
from app.db import kv_get
from app.importers import gdrive

from . import browse, inbox, left, nudges, render, unsubscribe

MAX_REPLY = 20_000
# Gmail takes messages up to 25 MB of files.
MAX_FILES = 25_000_000


class TooLarge(Exception):
    """The email's files are more than Gmail will send."""


def _headers(payload: dict) -> dict[str, str]:
    return {h["name"].lower(): h["value"] for h in payload.get("headers") or []}


def _body(payload: dict, snippet: str, message_id: str) -> dict:
    body = render.message_body(payload, message_id)
    body["text"] = body["text"] or snippet
    return body


def _calendar(payload: dict, message_id: str) -> str | None:
    """The calendar file an email came with, such as an invitation. The email can be read without it."""
    part = render.calendar_part(payload)
    if not part:
        return None
    try:
        return gmail_attachments._download(message_id, part).decode("utf-8", "replace")
    except gdrive.DriveError:
        return None


def _people(*values: str) -> list[dict]:
    """The people in some address headers, each once."""
    found: dict[str, dict] = {}
    for name, address in getaddresses([v for v in values if v]):
        if "@" in address:
            found.setdefault(address.lower(), {"name": name.strip().strip('"'), "address": address})
    return list(found.values())


def _answer(h: dict[str, str], me: set[str]) -> dict:
    """Who a reply to a message goes to, and who else is copied in when it goes to everyone."""
    if parseaddr(h.get("from", ""))[1].lower() in me:
        # Your own message: write again to the people you wrote to.
        to, others = _people(h.get("to", "")), _people(h.get("cc", ""))
    else:
        to, others = _people(h.get("reply-to") or h.get("from", "")), _people(h.get("to", ""), h.get("cc", ""))
    skip = me | {p["address"].lower() for p in to}
    return {"to": to, "others": [p for p in others if p["address"].lower() not in skip]}


def _mailing(msgs: list[dict], me: set[str]) -> dict | None:
    """The mailing list the latest message from someone else came from, when it says how to leave it."""
    for msg in reversed(msgs):
        row = browse.row(msg, me)
        if not row["mine"]:
            sender, address = row["sender"], row["address"]
            return {"sender": sender, "address": address, "list": left.key(address, sender),
                    "left": left.has_left(address, sender)} if unsubscribe.offered(msg, row) else None
    return None


def read(thread_id: str) -> dict:
    """The conversation's messages, oldest first, as plain text."""
    thread = mailboxes.current().conversation(thread_id)
    me = nudges.me()
    messages = []
    shown = browse.shown(thread)
    for msg in shown:
        labels = msg.get("labelIds") or []
        payload = msg.get("payload") or {}
        h = _headers(payload)
        name, address = parseaddr(h.get("from", ""))
        messages.append({
            "id": msg["id"],
            "from": name.strip().strip('"') or address, "address": address.lower(),
            "to": ", ".join(n or a for n, a in getaddresses([h.get("to", ""), h.get("cc", "")]) if a),
            "at": gmail_index.sent_at(msg).isoformat(timespec="seconds"),
            **_body(payload, msg.get("snippet", ""), msg["id"]),
            "calendar": _calendar(payload, msg["id"]),
            "mine": gmail_index.is_mine(msg, me),
            "unread": "UNREAD" in labels,
            "answer": _answer(h, me),
        })
    subject = next((_headers(m.get("payload") or {}).get("subject", "") for m in thread), "")
    return {"id": thread_id, "subject": re.sub(r"\s+", " ", subject).strip() or "(no subject)",
            "messages": messages, "mailing": _mailing(shown, me), "link": gmail_index.web_link(thread_id), "can_act": inbox.can_act(),
            "provider": mailboxes.current().name, "folders": mailboxes.current().folders,
            **inbox.kept_later(thread_id), "nudge": nudges.of(thread_id), "account_id": gdrive.current() or "main",
            **browse.state(thread)}


def _addresses(people: list[dict]) -> list[Address]:
    """Raises ValueError for one that can't be an email address."""
    return [Address(re.sub(r"[\x00-\x1f]+", " ", p.get("name") or "").strip(), addr_spec=p["address"].strip())
            for p in people]


def compose(subject: str, to: list[dict], cc: list[dict], bcc: list[dict]) -> EmailMessage:
    message = EmailMessage()
    # Someone named twice gets one copy, in the most visible place.
    seen: set[str] = set()
    for field, people in (("To", to), ("Cc", cc), ("Bcc", bcc)):
        fresh = []
        for p in people:
            if p["address"].strip().lower() not in seen:
                seen.add(p["address"].strip().lower())
                fresh.append(p)
        if fresh:
            message[field] = _addresses(fresh)
    if not seen:
        raise ValueError("nobody to send it to")
    # From the account the conversation is in.
    if kv_get(gdrive.key("gmail_address")):
        message["From"] = kv_get(gdrive.key("gmail_address"))
    message["Subject"] = re.sub(r"\s+", " ", subject).strip()
    return message


_IDS = re.compile(r"<[^<>\s]{1,500}>")
MAX_IDS = 20_000


def _in_answer_to(message: EmailMessage, h: dict[str, str]) -> None:
    # Only what is really an id: these are the sender's words, and a line break in one would stop the answer from being made.
    if own := _IDS.findall(h.get("message-id", "")[:MAX_IDS])[:1]:
        message["In-Reply-To"] = own[0]
        message["References"] = " ".join([*_IDS.findall(h.get("references", "")[:MAX_IDS]), *own])


def sent_to(message: EmailMessage) -> str:
    return str(message["To"] or message["Cc"] or message["Bcc"])


def reply(thread_id: str, text: str, everyone: bool = False, message_id: str | None = None,
          to: list[dict] | None = None, cc: list[dict] | None = None, bcc: list[dict] | None = None,
          files: list[tuple[str, str, bytes]] | None = None, nudge_at: str | None = None) -> dict:
    """Send a plain-text reply to a message in the conversation: the one named, else the latest from someone else.
    Without `to`, it goes to whoever sent that message, and with `everyone` to the others on it too. `files` are
    (name, type, bytes). With `nudge_at`, it comes back then if nobody has answered."""
    inbox._check()
    thread = mailboxes.current().conversation(
        thread_id, ["From", "To", "Cc", "Subject", "Reply-To", "Message-ID", "References",
                    "Authentication-Results"])
    me = nudges.me()
    msgs = [m for m in thread if "DRAFT" not in (m.get("labelIds") or [])]
    if message_id:
        msgs = [m for m in msgs if m["id"] == message_id]
    if not msgs:
        raise LookupError(message_id or thread_id)
    theirs = [m for m in msgs if not gmail_index.is_mine(m, me)]
    last = _headers((theirs or msgs)[-1]["payload"])
    answer = _answer(last, me)
    if to is None:
        to = answer["to"]
        cc = [*(cc or []), *(answer["others"] if everyone else [])]
    subject = last.get("subject", "")
    if not re.match(r"^\s*re:", subject, re.IGNORECASE):
        subject = f"Re: {subject}"
    message = compose(subject, to, cc or [], bcc or [])
    _in_answer_to(message, _headers(msgs[-1]["payload"]))
    message.set_content(text[:MAX_REPLY])
    for name, mime, data in files or []:
        attach(message, data, mime, name)
    sent = mailboxes.current().send(message, thread_id, answering=msgs[-1]["id"], small=not files)
    # Answered: it leaves Reply later.
    inbox.set_later(thread_id, False)
    nudges.sent(sent, message, nudge_at, thread_id)
    return {"id": sent.get("id"), "to": sent_to(message)}


def attach(message: EmailMessage, data: bytes, mime: str, name: str, cid: str = "") -> None:
    """Add a file to a message, or with `cid` a picture that its HTML shows."""
    main, _, sub = mime.partition(";")[0].strip().partition("/")
    # An attached email can't be sent encoded as one, so it goes as a plain file.
    if not re.fullmatch(r"[\w.+-]+/[\w.+-]+", f"{main}/{sub}") or main in ("message", "multipart"):
        main, sub = "application", "octet-stream"
    name = re.sub(r"[\x00-\x1f]+", " ", name)
    if cid:
        message.add_related(data, main, sub, cid=f"<{cid}>", filename=name, disposition="inline")
    else:
        message.add_attachment(data, main, sub, filename=name)


def forward(thread_id: str, message_id: str, text: str, to: list[dict], cc: list[dict], bcc: list[dict],
            files: list[tuple[str, str, bytes]] | None = None, nudge_at: str | None = None) -> dict:
    """Send one message on to other people as it came, with its pictures and files, below an optional note. `files`
    are more to send with it."""
    inbox._check()
    original = mailboxes.current().message(message_id)
    if not original or original.get("threadId") != thread_id:
        raise LookupError(message_id)
    payload = original.get("payload") or {}
    h = _headers(payload)
    subject = h.get("subject", "")
    if not re.match(r"^\s*fwd?:", subject, re.IGNORECASE):
        subject = f"Fwd: {subject}"
    # Checked before the files are fetched, so a mistyped address is refused at once.
    message = compose(subject, to, cc, bcc)
    _in_answer_to(message, h)
    parts = render.file_parts(payload)
    if sum(p["size"] for p in parts) + sum(len(data) for _, _, data in files or []) > MAX_FILES:
        raise TooLarge

    about = [(label, h[key]) for label, key in
             (("From", "from"), ("Date", "date"), ("Subject", "subject"), ("To", "to"), ("Cc", "cc")) if h.get(key)]
    plain, html, shown = render.to_forward(payload, about, text[:MAX_REPLY])
    message.set_content(plain)
    message.add_alternative(html, subtype="html")
    html_part = message.get_payload()[1]
    # Pictures shown in the message go in beside its HTML, the other files after it.
    for part in sorted(parts, key=lambda p: p["cid"] not in shown):
        data = gmail_attachments._download(message_id, part)
        if part["cid"] in shown:
            attach(html_part, data, part["mime"], part["name"], part["cid"])
        else:
            attach(message, data, part["mime"], part["name"])
    for name, mime, data in files or []:
        attach(message, data, mime, name)
    sent = mailboxes.current().send(message, thread_id)
    if nudge_at:
        nudges.sent(sent, message, nudge_at, thread_id)
    return {"id": sent.get("id"), "to": sent_to(message)}
