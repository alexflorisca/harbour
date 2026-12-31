import asyncio
import re
import time
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import File, Form, HTTPException, Path, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import AwareDatetime, BaseModel, BeforeValidator, Field, TypeAdapter, ValidationError

from app import gmail_attachments, mailboxes, unrelated
from app.db import kv_get
from app.importers import gdrive
from app.modules import Routes
from app.scheduler import queue_once
from app.web import file_headers

from . import browse, conversation, drafts, found, inbox, left, nudges, person, render, unsubscribe, waiting

routes = Routes()

THREAD = Path(pattern=r"^[0-9A-Za-z_-]{1,64}$")
MESSAGE = Path(pattern=r"^[0-9A-Za-z_-]{1,64}$")
PART = Path(pattern=r"^[0-9.]{1,32}$")
NEEDS_RECONNECT = re.compile(r"insufficient (?:authentication )?scopes|ACCESS_TOKEN_SCOPE_INSUFFICIENT|API 401\b",
                             re.IGNORECASE)
RECONNECT = "Reconnect Google to let Harbour archive and reply. Your mail stays as it is until then."
# Opening the page refreshes the inbox when the last refresh is older than this. New mail is picked up within
# seconds anyway, by watching the mailbox's history.
FRESH = timedelta(minutes=5)
# How long an open page's question is held. Short, as a restart of the server waits for the ones being held, and the app takes six
# seconds without an answer for a lost connection.
HOLD_SECONDS = 5


@contextmanager
def _gmail(ahead: bool = False):
    """For a route that asks Gmail for something. Someone is waiting for it, so it goes before what Harbour does in the
    background, unless it's `ahead` of anyone asking. Gmail's refusals become answers the page can show."""
    try:
        with nullcontext() if ahead else mailboxes.first():
            yield
    except inbox.NeedsPermission as e:
        raise HTTPException(403, str(e)) from e
    except mailboxes.MaybeSent as e:
        raise HTTPException(502, "The connection dropped while it was being sent, so it may have gone. Check Sent before "
                                 "sending it again.") from e
    except mailboxes.NotUnderstood as e:
        raise HTTPException(422, mailboxes.say(e)) from e
    except mailboxes.SignedOut as e:
        raise HTTPException(403, mailboxes.say(e)) from e
    except gdrive.NotConnected as e:
        raise HTTPException(400, "Connect Google in Settings first") from e
    except gdrive.DriveError as e:
        if NEEDS_RECONNECT.search(str(e)) and mailboxes.name_of(e) == "Gmail":
            raise HTTPException(403, RECONNECT) from e
        if gdrive.is_transient(e):
            raise HTTPException(502, f"{mailboxes.name_of(e)} isn't answering right now. Try again in a moment.") from e
        raise HTTPException(502, mailboxes.say(e)) from e


_AWARE = TypeAdapter(AwareDatetime)


def _moment(at: object) -> str:
    try:
        return _AWARE.validate_python(at).astimezone(UTC).isoformat(timespec="seconds")
    except OverflowError as e:
        raise ValueError("not a day anyone will see") from e


# A moment in any time zone, as the database keeps them.
Moment = Annotated[str, BeforeValidator(_moment)]

ACCOUNT = Field(default=None, max_length=128)
BATCH = Field(default=None, min_length=1, max_length=64)


class ArchiveIn(BaseModel):
    threads: list[str] = Field(default_factory=list, max_length=2000)
    older: bool = False
    # The one account shown, so older read mail is archived there alone.
    account: str | None = ACCOUNT
    # Archives with the same one share a notification on the page, and its Undo.
    batch: str | None = BATCH


class UndoIn(BaseModel):
    batch: str | None = BATCH


class DealtWithIn(BaseModel):
    older: bool = False
    account: str | None = ACCOUNT


class LaterIn(BaseModel):
    later: bool = True
    # Out of the way until then. Without it, kept in sight.
    until: Moment | None = None


class WaitingIn(BaseModel):
    # Whether they are waiting for a reply.
    waiting: bool
    # Said while going over what the AI thought.
    checked: bool = False


class ShownIn(BaseModel):
    shown: bool


class NudgeIn(BaseModel):
    # When to bring it back if nobody has answered; null puts the reminder away.
    at: Moment | None


class ReadIn(BaseModel):
    read: bool = True


class StarIn(BaseModel):
    starred: bool = True


class MoveIn(BaseModel):
    to: Literal["inbox", "trash", "spam"]
    # As for archives: moves with the same one share a notification, and its Undo.
    batch: str | None = BATCH


LABEL = r"^[0-9A-Za-z_-]{1,100}$"
# One the person made. Gmail's own, such as TRASH, move mail about.
OWN_LABEL = r"^Label_[0-9A-Za-z_-]{1,100}$"


class LabelsIn(BaseModel):
    add: list[Annotated[str, Field(pattern=OWN_LABEL)]] = Field(default_factory=list, max_length=100)
    remove: list[Annotated[str, Field(pattern=OWN_LABEL)]] = Field(default_factory=list, max_length=100)
    batch: str | None = BATCH


class SenderIn(BaseModel):
    address: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]*@[^@\s]+$")
    box: Literal["important", "new", "feed", "promo", "paper"] | None


class ListIn(BaseModel):
    list: str = Field(min_length=3, max_length=700)


class PersonIn(BaseModel):
    name: str = Field(default="", max_length=300)
    address: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s<>,;]+@[^@\s<>,;]+$")


def _people() -> list[PersonIn]:
    return Field(default_factory=list, max_length=100)


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=conversation.MAX_REPLY)
    # The message being answered; without it, the latest from someone else.
    message: str | None = Field(default=None, pattern=r"^[0-9A-Za-z_-]{1,64}$")
    # Without anyone here, it goes to whoever sent that message, and with `everyone` to the others on it too.
    to: list[PersonIn] | None = Field(default=None, max_length=100)
    cc: list[PersonIn] = _people()
    bcc: list[PersonIn] = _people()
    everyone: bool = False
    # Bring it back then if nobody has answered.
    nudge_at: Moment | None = None


class ForwardIn(BaseModel):
    message: str = Field(pattern=r"^[0-9A-Za-z_-]{1,64}$")
    text: str = Field(default="", max_length=conversation.MAX_REPLY)
    to: list[PersonIn] = _people()
    cc: list[PersonIn] = _people()
    bcc: list[PersonIn] = _people()
    nudge_at: Moment | None = None


class DraftIn(BaseModel):
    # The Google account to send from: "main", or another's id. The first one when left out.
    account: str | None = ACCOUNT
    to: list[PersonIn] = _people()
    cc: list[PersonIn] = _people()
    bcc: list[PersonIn] = _people()
    subject: str = Field(default="", max_length=1000)
    html: str = Field(default="", max_length=render.MAX_HTML)
    nudge_at: Moment | None = None


@routes.get("/api/mail")
def mail_view():
    """The sorted inbox. Asks for a refresh in the background when an account's copy is more than a few minutes
    old."""
    for account in inbox.accounts():
        with gdrive.using(account):
            last = kv_get(gdrive.key("mail_refresh_started"))
            if not last or datetime.fromisoformat(last) < datetime.now(UTC) - FRESH:
                queue_once("mail_refresh")
    return inbox.view()


@routes.get("/api/mail/changed")
async def mail_changed(since: str = Query(max_length=64)):
    """Answers as soon as the inbox is another than `since`, or in a few seconds if it isn't. An open page asks this over and
    over, and mailboxes are only asked for new mail every few seconds while one does."""
    until = time.monotonic() + HOLD_SECONDS
    while inbox.version() == since and time.monotonic() < until:
        await run_in_threadpool(inbox.look)
        if inbox.version() == since:
            await asyncio.sleep(0.25)
    return {"version": inbox.version()}


@routes.post("/api/mail/refresh", status_code=202)
def mail_refresh():
    if not inbox.granted():
        raise HTTPException(400, "Connect your email in Settings first")
    inbox.queue_refresh()
    return {"refreshing": True}


@routes.post("/api/mail/archive")
def mail_archive(body: ArchiveIn):
    with _gmail():
        return {"archived": inbox.archive(body.threads, older=body.older, only=body.account, batch=body.batch)}


@routes.post("/api/mail/archive-dealt-with")
def mail_archive_dealt_with(body: DealtWithIn):
    with _gmail():
        return {"archived": inbox.archive_dealt_with(body.older, only=body.account)}


@routes.post("/api/mail/undo")
def mail_undo(body: UndoIn | None = None):
    with _gmail():
        return {"restored": inbox.undo(body.batch if body else None)}


@routes.get("/api/mail/with")
def mail_with(address: list[str] = Query(default_factory=list, max_length=20), skip: int = Query(0, ge=0),
              limit: int | None = Query(None, ge=1, le=100), between: int = Query(1, ge=1, le=20),
              beside: str | None = Query(None, pattern=unrelated.KEY)):
    """Every conversation with someone, a page at a time, by any of their addresses. `next` is the
    `skip` that carries on, or null at the end. With several people's addresses, `between` leaves out conversations
    that have fewer of them. `beside` is what they are shown with, such as "event:…": those the person said don't
    belong there are left out."""
    if not inbox.granted():
        raise HTTPException(400, "Connect your email in Settings first")
    limit = limit or person.PAGE
    threads = person.conversations([a for a in address if len(a) <= 320], skip, limit, between,
                                   unrelated.ids("mail", unrelated.to(unrelated.kept_as(beside))) if beside else ())
    return {"threads": threads, "next": skip + limit if len(threads) == limit else None}


@routes.get("/api/mail/waiting")
def mail_waiting():
    """Who is waiting for a reply, longest first."""
    return {"people": waiting.people() if inbox.granted() else []}


@routes.get("/api/mail/waiting/picks")
def mail_waiting_picks():
    """What the AI thinks of each unanswered email, to check."""
    waiting.prepare()
    return waiting.picks()


@routes.put("/api/mail/waiting/shown", status_code=204)
def mail_waiting_shown(body: ShownIn):
    """Whether Contacts says who is waiting."""
    waiting.show(body.shown)


@routes.put("/api/mail/threads/{thread_id}/waiting", status_code=204)
def mail_waiting_say(body: WaitingIn, thread_id: str = THREAD):
    try:
        waiting.say(thread_id, body.waiting, body.checked)
    except LookupError as e:
        raise HTTPException(404, "That email has been answered or archived since") from e


@routes.get("/api/mail/threads/{thread_id}")
def mail_thread(thread_id: str = THREAD, ahead: bool = False):
    """A conversation, read from Gmail. `ahead` is for one fetched before anyone opened it, which waits its turn."""
    with _gmail(ahead), gdrive.using(inbox.account_of_thread(thread_id)):
        return {**conversation.read(thread_id), "waiting": waiting.of(thread_id)}


@routes.get("/api/mail/threads/{thread_id}/event")
def mail_event(thread_id: str = THREAD):
    """The event an email could become, read when the person asks to add it. Nothing is added here."""
    with _gmail(), gdrive.using(inbox.account_of_thread(thread_id)):
        return found.event(thread_id)


@routes.post("/api/mail/threads/{thread_id}/task", status_code=201)
def mail_task(thread_id: str = THREAD):
    """Makes a task of what an email asks for, linked to it, with one under it for each thing when there are several."""
    with _gmail(), gdrive.using(inbox.account_of_thread(thread_id)):
        return found.make_task(thread_id)


@routes.put("/api/mail/threads/{thread_id}/read", status_code=204)
def mail_read(body: ReadIn, thread_id: str = THREAD):
    with _gmail():
        inbox.mark_read(thread_id, body.read)


@routes.put("/api/mail/threads/{thread_id}/later", status_code=204)
def mail_later(body: LaterIn, thread_id: str = THREAD):
    inbox.set_later(thread_id, body.later, body.until)


@routes.put("/api/mail/threads/{thread_id}/nudge", status_code=204)
def mail_nudge(body: NudgeIn, thread_id: str = THREAD):
    """Pick the day an email you sent comes back if nobody has answered, or put its reminder away."""
    with _gmail(), gdrive.using(inbox.account_of_thread(thread_id)):
        try:
            nudges.put(thread_id, body.at)
        except LookupError as e:
            raise HTTPException(422, "You haven’t written in this conversation") from e


@routes.post("/api/mail/threads/{thread_id}/nudge/restore", status_code=204)
def mail_nudge_restore(thread_id: str = THREAD):
    """Undo putting a reminder away."""
    nudges.restore(thread_id)


@routes.get("/api/mail/find")
def mail_find(q: str = Query(default="", max_length=500),
              place: Literal["all", "starred", "sent", "spam", "trash"] = "all",
              label: str | None = Query(default=None, pattern=LABEL), account: str | None = Query(default=None, max_length=128),
              after: str | None = Query(default=None, max_length=20_000)):
    """Search all of Gmail, or look in one of its places or labels, a page at a time."""
    if not inbox.granted():
        raise HTTPException(400, "Connect your email in Settings first")
    with _gmail():
        try:
            return browse.find(q, place, label, account, after)
        except LookupError as e:
            raise HTTPException(422, "Search again") from e


@routes.get("/api/mail/labels")
def mail_labels(account: str | None = Query(default=None, max_length=128)):
    with _gmail():
        return {"labels": browse.labels(account)}


@routes.put("/api/mail/threads/{thread_id}/star", status_code=204)
def mail_star(body: StarIn, thread_id: str = THREAD):
    with _gmail(), gdrive.using(inbox.account_of_thread(thread_id)):
        browse.star(thread_id, body.starred)


@routes.put("/api/mail/threads/{thread_id}/labels", status_code=204)
def mail_label(body: LabelsIn, thread_id: str = THREAD):
    with _gmail(), gdrive.using(inbox.account_of_thread(thread_id)):
        browse.set_labels(thread_id, body.add, body.remove, body.batch)


@routes.post("/api/mail/threads/{thread_id}/move", status_code=204)
def mail_move(body: MoveIn, thread_id: str = THREAD):
    """To the trash or spam, which Undo takes back, or to the inbox from wherever it is."""
    with _gmail():
        if body.to != "inbox":
            inbox.archive([thread_id], batch=body.batch, label=body.to.upper())
            return
        with gdrive.using(inbox.account_of_thread(thread_id)):
            browse.to_inbox(thread_id)


@contextmanager
def _sending():
    """Why an email couldn't be sent, as answers the page can show."""
    try:
        yield
    except LookupError as e:
        raise HTTPException(404, "That email has gone") from e
    except conversation.TooLarge as e:
        raise HTTPException(422, "Its files are over 25 MB, more than can be sent") from e
    except ValueError as e:
        raise HTTPException(422, "Check the email addresses: one of them isn’t right") from e


def _dump(people: list[PersonIn]) -> list[dict]:
    return [p.model_dump() for p in people]


@routes.post("/api/mail/threads/{thread_id}/reply")
def mail_reply(body: ReplyIn, thread_id: str = THREAD):
    with _gmail(), gdrive.using(inbox.account_of_thread(thread_id)):
        with _sending():
            sent = conversation.reply(thread_id, body.text, body.everyone, body.message,
                                      None if body.to is None else _dump(body.to), _dump(body.cc), _dump(body.bcc),
                                      nudge_at=body.nudge_at)
        queue_once("mail_refresh")
    return sent


@routes.post("/api/mail/threads/{thread_id}/forward")
def mail_forward(body: ForwardIn, thread_id: str = THREAD):
    """Send one email of a conversation on to other people, files included."""
    with _gmail(), gdrive.using(inbox.account_of_thread(thread_id)):
        with _sending():
            sent = conversation.forward(thread_id, body.message, body.text, _dump(body.to), _dump(body.cc),
                                        _dump(body.bcc), nudge_at=body.nudge_at)
        queue_once("mail_refresh")
    return sent


@routes.post("/api/mail/threads/{thread_id}/{kind}/files")
def mail_answer_with_files(kind: Literal["reply", "forward"], thread_id: str = THREAD, body: str = Form(max_length=200_000),
                           file: list[UploadFile] = File(max_length=100)):
    """A reply or a forward with files of its own: `body` is the JSON the plain routes take."""
    try:
        words = (ReplyIn if kind == "reply" else ForwardIn).model_validate_json(body)
    except ValidationError as e:
        raise HTTPException(422, "Something in this email isn’t right") from e
    files, total = [], 0
    for f in file:
        data = f.file.read(conversation.MAX_FILES + 1 - total)
        total += len(data)
        if total > conversation.MAX_FILES:
            raise HTTPException(413, "An email can carry up to 25 MB of files")
        files.append((f.filename or "file", f.content_type or "", data))
    who = _dump(words.cc), _dump(words.bcc)
    with _gmail(), gdrive.using(inbox.account_of_thread(thread_id)):
        with _sending():
            if isinstance(words, ReplyIn):
                sent = conversation.reply(thread_id, words.text, words.everyone, words.message,
                                          None if words.to is None else _dump(words.to), *who, files=files,
                                          nudge_at=words.nudge_at)
            else:
                sent = conversation.forward(thread_id, words.message, words.text, _dump(words.to), *who, files=files,
                                            nudge_at=words.nudge_at)
        queue_once("mail_refresh")
    return sent


@contextmanager
def _draft():
    try:
        yield
    except drafts.Busy as e:
        raise HTTPException(409, "This email is already on its way") from e
    except LookupError as e:
        raise HTTPException(404, "That account isn’t connected any more" if e.args == ("account",)
                            else "This draft has gone") from e
    except conversation.TooLarge as e:
        raise HTTPException(413, "An email can carry up to 25 MB of files") from e


DRAFT = Path(pattern=r"^[0-9a-f]{32}$")
# Its own, since FastAPI gives both parameters the first one's value when they share a Path.
DRAFT_FILE = Path(pattern=r"^[0-9a-f]{32}$")


@routes.get("/api/mail/drafts")
def mail_drafts():
    """New emails still being written, and any that couldn't be sent."""
    return {"drafts": drafts.listing(), "senders": drafts.senders()}


@routes.post("/api/mail/drafts", status_code=201)
def mail_draft_new(body: DraftIn):
    with _draft():
        return drafts.create(body.model_dump())


@routes.get("/api/mail/drafts/{draft_id}")
def mail_draft(draft_id: str = DRAFT):
    with _draft():
        return drafts.get(draft_id)


@routes.put("/api/mail/drafts/{draft_id}")
def mail_draft_save(body: DraftIn, draft_id: str = DRAFT):
    with _draft():
        return drafts.save(draft_id, body.model_dump())


@routes.delete("/api/mail/drafts/{draft_id}", status_code=204)
def mail_draft_discard(draft_id: str = DRAFT):
    with _draft():
        drafts.discard(draft_id)


@routes.post("/api/mail/drafts/{draft_id}/restore")
def mail_draft_restore(draft_id: str = DRAFT):
    """Undo: take back an email sent a moment ago, or a draft just discarded."""
    with _draft():
        return drafts.restore(draft_id)


@routes.post("/api/mail/drafts/{draft_id}/send")
def mail_draft_send(draft_id: str = DRAFT):
    """Send it in a few seconds; until then it can be restored."""
    with _gmail(), _draft():
        try:
            return drafts.send(draft_id)
        except ValueError as e:
            raise HTTPException(422, "Check the email addresses: one of them isn’t right") from e


@routes.post("/api/mail/drafts/{draft_id}/files", status_code=201)
def mail_draft_attach(draft_id: str = DRAFT, file: UploadFile = File()):
    with _draft():
        data = file.file.read(drafts.MAX_FILES + 1)
        return drafts.add_file(draft_id, file.filename or "file", file.content_type or "", data)


@routes.delete("/api/mail/drafts/{draft_id}/files/{file_id}", status_code=204)
def mail_draft_detach(draft_id: str = DRAFT, file_id: str = DRAFT_FILE):
    with _draft():
        drafts.remove_file(draft_id, file_id)


@routes.get("/api/mail/people")
def mail_people(q: str = Query(default="", max_length=100)):
    """People to offer while an address is typed."""
    return {"people": person.suggest(q)}


@routes.put("/api/mail/senders", status_code=204)
def mail_sender(body: SenderIn):
    inbox.set_box(body.address, body.box)


@routes.post("/api/mail/threads/{thread_id}/unsubscribe")
def mail_unsubscribe(thread_id: str = THREAD):
    """Leave the mailing list behind a conversation, in the background, and archive the sender's mail."""
    with _gmail(), gdrive.using(inbox.account_of_thread(thread_id)):
        try:
            return unsubscribe.leave(thread_id)
        except LookupError as e:
            raise HTTPException(404, "This email doesn’t say how to unsubscribe") from e
        except unsubscribe.Refused as e:
            raise HTTPException(422, f"Couldn’t unsubscribe: {e}") from e


@routes.get("/api/mail/left")
def mail_left():
    """The lists left from Harbour, and how much of their mail has been kept out since."""
    return {"lists": left.lists()}


@routes.post("/api/mail/left/allow")
def mail_left_allow(body: ListIn):
    """Let a list's mail into the inbox again, with what was kept out lately."""
    with _gmail():
        return {"restored": left.allow(body.list)}


@routes.get("/api/mail/messages/{message_id}/attachments/{part_id}")
def mail_attachment(message_id: str = MESSAGE, part_id: str = PART, download: bool = False):
    """One of an email's files, or a picture embedded in it, fetched from Gmail when opened."""
    if not inbox.granted():
        raise HTTPException(400, "Connect your email in Settings first")
    with _gmail(), gdrive.using(inbox.account_of_message(message_id)):
        msg = gmail_attachments.fetch_message(message_id)
        part = render.find_file((msg or {}).get("payload") or {}, part_id)
        if not part:
            raise HTTPException(404, "That file isn’t in this email any more")
        data = gmail_attachments._download(message_id, part)
    media_type, headers = file_headers(part["name"], part["mime"], download)
    return Response(data, media_type=media_type, headers={**headers, "Cache-Control": "private, max-age=3600"})
