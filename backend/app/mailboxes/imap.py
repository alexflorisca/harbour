"""Any other mailbox: iCloud, Fastmail, Yahoo and whoever else speaks IMAP.

`imap_server` reaches it, `imap_places` keeps the list of what is in it, `rfc822` reads an email. This says what
to do there.

IMAP has a command that deletes for good, and no permission that rules it out, so what is written here has to. An email
only ever moves. Where the server can't move one itself, it is copied, the copy is looked for, and then that one email is
taken out of the folder it was in (UID EXPUNGE with its number, never EXPUNGE or CLOSE, which would take whatever another
app had marked). Where that can't be done either, the mailbox is only read. And before anything is done to an email, it
is read again to be sure its number is still its own.
"""

import base64
import contextlib
import html
import json
import logging
import re
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Literal

from imapclient import exceptions

from .. import tenant
from ..db import connect, kv_get, kv_set, transaction
from ..importers import gdrive
from . import connected, imap_places, imap_server, query, rfc822, smtp
from .base import (
    AWAY,
    PROMOTIONS,
    Changes,
    Gone,
    Listing,
    Mailbox,
    Page,
    PartlyMoved,
    Place,
    Ref,
    State,
    TooOld,
    is_selling,
)
from .imap_places import Folder, by_folder, folders, look, of_kind, open_folder, places
from .imap_server import FolderGone, Session, session

log = logging.getLogger(__name__)

PLACES = {"archive": "ARCHIVE", "trash": "TRASH", "spam": "SPAM"}
CALLED = {"ARCHIVE": "Archive", "SENT": "Sent", "TRASH": "Trash", "SPAM": "Junk"}
# Mail in these isn't worth finding in a search.
NOT_READ = {"TRASH", "SPAM", "DRAFT"}
# As many as someone waits for when a folder is opened for the first time. The rest follow with the search index.
NEWEST = 1500
# In one go with the connection, so whoever is waiting gets a turn.
A_TURN = 1000
MOST_OLDER = 1000
EMAILS_AT_ONCE = 25
MOVES_AT_ONCE = 200
# Enough of an email's words to show below its subject.
GLIMPSE = 3000
MOST_WHOLE = 5_000_000
# A conversation's latest emails, which is as many as open at once.
MOST_OPENED = 150
# An email made of more pieces of writing than this shows the rest as files. Its parts are asked for this many at a time.
MOST_WORDS = 60
# Bytes of writing read of one email, and asked for in one go.
MOST_WRITTEN = 5_000_000
MOST_ASKED = 40_000_000
WORDS_AT_ONCE = 20


class Imap(Mailbox):
    folders = True

    @property
    def name(self) -> str:  # type: ignore[override]
        return imap_server.name()

    def can_act(self) -> bool:
        kept = json.loads(kv_get(gdrive.key(imap_server.SETTINGS)) or "null") or {}
        return bool({"MOVE", "UIDPLUS"} & set(kept.get("able") or []))

    def state(self) -> State:
        with session() as s:
            inbox = _known(s, "INBOX")
            asked = ["MESSAGES", "UIDNEXT", "UIDVALIDITY", "UNSEEN", *(["HIGHESTMODSEQ"] if s.tracks else [])]
            told = _status(s, inbox.name, asked)
            total = _many()
            if total is None:
                total = sum(_status(s, f.name, ["MESSAGES"]).get(b"MESSAGES", 0) for f in folders(s).values())
        # One that couldn't be read when it came is worth another look once it's time to ask for it again.
        again = imap_places.overdue(inbox.name, told.get(b"UIDVALIDITY", 0))
        marker = json.dumps([*(told.get(k.encode()) for k in asked), *again])
        return State((connected.get(gdrive.current()) or {}).get("email") or "", marker, total or None)

    def arrived(self, since: str) -> list[Ref]:
        try:
            _, following, validity = json.loads(since)[:3]
        except (ValueError, TypeError):
            return []
        if not following:
            return []
        with session() as s:
            inbox = _known(s, "INBOX").name
            look(s, inbox, NEWEST)
        return _refs(_rows("folder = ? AND validity = ? AND uid >= ? AND deleted = 0 ORDER BY uid DESC", inbox, validity, following))

    # ---------- reading ----------

    def message(self, message_id: str, headers: list[str] | None = None) -> dict | None:
        return next(iter(self.messages([message_id], headers)), None)

    def messages(self, ids: list[str], headers: list[str] | None = None) -> Iterable[dict]:
        found: dict[str, dict] = {}
        step = imap_server.at_once(EMAILS_AT_ONCE)
        for start in range(0, len(ids), step):
            some = ids[start:start + step]
            with session() as s:
                found.update(_read(s, some, headers is None))
        if headers is None and (missing := [i for i in ids if i not in found]):
            # Gone since, or the server won't give it: then it's asked for again, and at last found by its subject.
            there = {p.id for p in places(missing)}
            if len(ids) >= imap_places.TOO_MANY_ODD and len(there) == len(set(ids)):
                raise gdrive.DriveError(f"{self.name} API 503: it won't give any emails just now")
            found.update(_by_the_list([i for i in missing if i in there and not connected.wait_for(i)], ""))
        return [found[i] for i in ids if i in found]

    def conversation(self, thread_id: str, headers: list[str] | None = None, marks: bool = False) -> list[dict]:
        thread_id = imap_places.now_part_of(thread_id)
        with session() as s:
            known = folders(s)
            with connect() as c:
                # What was in it when last read, for the index too.
                had = {r[0] for r in c.execute(
                    "SELECT id FROM mail_places WHERE account = ? AND deleted = 0 AND thread = ? UNION "
                    "SELECT id FROM gmail_messages WHERE account = ? AND thread_id = ?", (gdrive.current(), thread_id) * 2)}
            # Where an answer would be, and wherever the rest of it is.
            for name in dict.fromkeys([_known(s, "INBOX").name, *([sent.name] if (sent := of_kind(s, "SENT")) else []),
                                       *(r["folder"] for r in _rows("thread = ?", thread_id))]):
                if name in known:
                    with contextlib.suppress(FolderGone):
                        look(s, name, NEWEST)
            _find_moved(s, had)
            rows = _rows("thread = ? AND deleted = 0 ORDER BY at, n", imap_places.now_part_of(thread_id))
            ids = list(dict.fromkeys(r["id"] for r in rows))
            if not ids:
                raise Gone("That email isn't there any more")
            if marks:
                return [{"id": i, "threadId": rows[0]["thread"], "labelIds": _labels([r for r in rows if r["id"] == i], known),
                         "internalDate": str(next(r["at"] for r in rows if r["id"] == i) * 1000)} for i in ids]
            earlier, ids = (len(ids) - MOST_OPENED, ids[-MOST_OPENED:]) if headers is None and len(ids) > MOST_OPENED else (0, ids)
            found: dict[str, dict] = {}
            step = imap_server.at_once(EMAILS_AT_ONCE)
            for start in range(0, len(ids), step):
                found.update(_read(s, ids[start:start + step], headers is None))
        there = {p.id for p in places(ids)}
        # Never one less without a word.
        found.update(_by_the_list([i for i in ids if i not in found and i in there], "[Harbour couldn’t read this email. Look for it in "
                                  "another mail app.]"))
        if not found:
            raise Gone("That email isn't there any more")
        if earlier:
            _add_note(next(found[i] for i in ids if i in found), f"[{earlier} earlier emails in this conversation aren’t shown.]")
        return [found[i] for i in ids if i in found]

    def attachment(self, message_id: str, body: dict) -> bytes:
        if data := body.get("data"):
            return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
        encoding, _, number = str(body.get("attachmentId") or "").partition(":")
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", number):
            raise Gone("That file isn't there any more")
        with session() as s:
            for name, uid in _surely_at(s, message_id):
                if (content := _piece_by_piece(s, uid, number)) is not None:
                    log.debug("read a file from %s", name)
                    return rfc822.decoded(content, encoding)
        raise Gone("That email isn't there any more")

    def holds(self, thread_id: str) -> bool:
        return bool(connected.theirs([thread_id]))

    # ---------- the inbox ----------

    def listing(self, days: int, limit: int, older: int, kept: set[str]) -> Listing:
        with session() as s:
            inbox, sent = _known(s, "INBOX"), of_kind(s, "SENT")
            for folder in filter(None, (inbox, sent)):
                look(s, folder.name, NEWEST)
        start = int(time.time()) - days * 86400
        recent = _rows("folder = ? AND deleted = 0 AND at >= ? ORDER BY at DESC, n DESC LIMIT ?", inbox.name, start, limit)
        before = _rows("folder = ? AND deleted = 0 AND at < ? ORDER BY at DESC, n DESC LIMIT ?", inbox.name, start, older)
        recent += [r for r in before if r["thread"] in kept]
        mine = _rows("folder = ? AND deleted = 0 AND at >= ? ORDER BY at DESC, n DESC LIMIT ?", sent.name, start, limit) if sent else []
        return Listing(_refs(recent), {r["id"] for r in recent if not r["seen"]}, {r["id"] for r in recent if r["starred"]},
                       {r["id"] for r in recent if r["files"]}, _refs(before), _refs(mine))

    def _older(self, days: int, what: str, limit: int, s: Session) -> list:
        return _rows("folder = ? AND deleted = 0 AND seen = 1 AND starred = 0 AND at < ? ORDER BY at DESC, n DESC LIMIT ?",
                     _known(s, "INBOX").name, int(time.time()) - days * 86400, limit, what=what)

    def older_read_count(self, days: int) -> int:
        with session() as s:
            return len({r["id"] for r in self._older(days, "id", -1, s)})

    def older_read(self, days: int) -> list[Ref]:
        with session() as s:
            # Not every server says what has been starred or marked unread since, and these are about to be moved.
            asked = self._older(days, "*", MOST_OLDER, s)
            for folder, some in by_folder(places(r["id"] for r in asked)):
                if folder == _known(s, "INBOX").name:
                    validity = open_folder(s, folder)[b"UIDVALIDITY"]
                    imap_places.marks_of(s, folder, validity, [p.uid for p in some if p.validity == validity])
            # Of those asked about, and no others, which would take the place of any that drop out.
            still = {r["n"] for r in self._older(days, "n", -1, s)}
            return _refs(r for r in asked if r["n"] in still)

    # ---------- finding ----------

    def find(self, q: str, place: Place, label: str | None, after: str | None, size: int) -> tuple[list[str], str | None]:
        wanted = query.read(q, self.name, gdrive.email_of() or "")
        if place == "starred":
            wanted.starred = True
        kind = {"sent": "SENT", "spam": "SPAM", "trash": "TRASH"}.get(place)
        words: dict[str, set[int]] | None = None
        with session() as s:
            known = folders(s)
            if kind:
                where = [f.name for f in known.values() if f.kind == kind]
            elif label:
                where = [f.name for f in known.values() if f.label == label]
            else:
                where = [f.name for f in known.values() if f.kind not in NOT_READ]
            if kind or label:
                for name in where:
                    look(s, name, NEWEST)
            if kind in AWAY and wanted.words:
                # These aren't in Harbour's own index, so the server is asked.
                asked = {name: _asked(s, name, wanted.words) for name in where}
                # Then by what is in Harbour's list: subjects and people.
                words = None if None in asked.values() else asked  # type: ignore[assignment]
        if not where:
            return [], None
        try:
            start = [int(n) for n in json.loads(after)] if after else None
            if start and len(start) != 2:
                raise ValueError
        except (ValueError, TypeError) as e:
            raise LookupError("cursor") from e
        tests, values = _tests(wanted, words is None)
        rows = _rows(f"deleted = 0 AND folder IN (SELECT value FROM json_each(?)) {tests} ORDER BY at DESC, n DESC",
                     json.dumps(where), *values, what="n, uid, folder, thread, at")
        found: dict[str, tuple[int, int]] = {}
        for r in rows:
            if words is None or r["uid"] in words[r["folder"]]:
                # A conversation is shown once, where its newest match is.
                found.setdefault(r["thread"], (r["at"], r["n"]))
        rest = [(t, at) for t, at in found.items() if not start or at < (start[0], start[1])]
        page = rest[:size]
        return [t for t, _ in page], json.dumps(page[-1][1]) if len(rest) > size else None

    def labels(self) -> list[dict]:
        with session() as s:
            return [{"id": f.label, "name": f.shown} for f in folders(s, fresh=True).values() if not f.kind]

    # ---------- changing ----------

    def mark(self, ids: list[str], read: bool | None = None, starred: bool | None = None) -> None:
        def those(some: Iterable[imap_places.Place]) -> set[str]:
            done: set[str] = set()
            for folder, here in by_folder(some):
                try:
                    sure = imap_places.surely(s, folder, here, change=True)
                except FolderGone:
                    continue
                uids = [p.uid for p in sure]
                for flag, on in ((b"\\Seen", read), (b"\\Flagged", starred)):
                    if on is not None and uids:
                        (s.client.add_flags if on else s.client.remove_flags)(uids, [flag], silent=True)
                _marked(sure, read, starred)
                done |= {p.id for p in sure}
            return done

        with session() as s:
            found = places(ids)
            if missing := {p.id for p in found} - those(found):
                # Moved by another app since.
                for name in {p.folder for p in found if p.id in missing}:
                    with contextlib.suppress(FolderGone):
                        look(s, name, NEWEST)
                _find_moved(s, missing)
                those(places(missing))

    def _move(self, going: list[tuple[imap_places.Place, str]]) -> dict[str, str]:
        """Move copies of emails, each to its own folder. Returns the folders each email was in."""
        if not self.can_act():
            raise gdrive.DriveError(f"{self.name} API 403: This mail server has no safe way to move an email, so Harbour only reads it")
        was: dict[str, list[str]] = {}
        groups: dict[tuple[str, str], list[imap_places.Place]] = {}
        for place, to in going:
            if place.folder != to:
                groups.setdefault((place.folder, to), []).append(place)

        def moved(some: list[imap_places.Place]) -> None:
            for p in some:
                was.setdefault(p.id, []).append(p.folder)

        try:
            for (source, goal), whole in groups.items():
                for start in range(0, len(whole), MOVES_AT_ONCE):
                    _shift(source, goal, whole[start:start + MOVES_AT_ONCE], moved)
        except Exception as e:
            if isinstance(e, FolderGone):
                imap_places.forget_folders()
            raise PartlyMoved(_joined(was), e) from e
        return _joined(was)

    def _surely(self, attempt: Callable[[], dict[str, str]]) -> dict[str, str]:
        """Move messages, looking the folders up again if one turns out to have gone."""
        try:
            return attempt()
        except (PartlyMoved, FolderGone) as e:
            if not isinstance(e, FolderGone) and not isinstance(e.why, FolderGone):
                raise
            imap_places.forget_folders()
            was = e.was if isinstance(e, PartlyMoved) else {}
            try:
                return _merged(was, attempt())
            except PartlyMoved as again:
                raise PartlyMoved(_merged(was, again.was), again.why) from again.why
            except gdrive.DriveError as again:
                raise PartlyMoved(was, again) from again

    def move(self, ids: list[str], to: Literal["archive", "trash", "spam"]) -> dict[str, str]:
        def attempt() -> dict[str, str]:
            with session() as s:
                goal, inbox = _known(s, PLACES[to]).name, _known(s, "INBOX").name
                look(s, inbox, NEWEST)
                there = [f.name for f in folders(s).values() if f.kind == PLACES[to]]
            # Archiving takes mail out of the inbox. What has been filed somewhere since the page was read stays there.
            return self._move([(p, goal) for p in places(ids) if p.folder not in there and (to != "archive" or p.folder == inbox)])

        with _one_at_a_time():
            return self._surely(attempt)

    def put_back(self, moved: list[str], away: str | None, inbox: list[str], was: dict[str, str]) -> set[str]:
        there: set[str] = set()
        if not was:
            return there

        def attempt() -> dict[str, str]:
            with session() as s:
                known = folders(s, fresh=True)
                put = _known(s, PLACES[away or "archive"]).name if away in (None, *PLACES) else next(
                    (f.name for f in known.values() if f.label == away), None)
                if not put:
                    return {}
                look(s, put, NEWEST)
                home = _known(s, "INBOX").name
                trash = of_kind(s, "TRASH")

            def goal(name: str) -> str:
                # A folder thrown away since goes for good when the trash is emptied, with what is in it.
                gone = name not in known or (known[name].kind == "TRASH" and trash and name != trash.name)
                return home if gone else name

            # Only what the move took, and only while it is still where the move put it.
            going, left = [], {i: was[i].split("\n") for i in {*moved, *inbox} if i in was}
            for names in left.values():
                # The inbox before the rest, should fewer copies be there than were taken.
                names.sort(key=lambda name: goal(name) == home)
            # The newest there first: that is what was moved, whatever else was there already.
            now = places(left)
            # Put back already, by an earlier try or by hand.
            for p in now:
                back = next((name for name in left[p.id] if p.folder == goal(name)), None)
                if back:
                    left[p.id].remove(back)
                    there.add(p.id)
            for p in reversed(now):
                if p.folder == put and left[p.id]:
                    going.append((p, goal(left[p.id].pop())))
            return self._move(going)

        try:
            with _one_at_a_time():
                return there | set(self._surely(attempt))
        except PartlyMoved as e:
            raise PartlyMoved({**dict.fromkeys(there, ""), **e.was}, e.why) from e.why

    def to_inbox(self, messages: list[dict]) -> list[str]:
        with _one_at_a_time():
            return self._to_inbox(messages)

    def _to_inbox(self, messages: list[dict]) -> list[str]:
        labels = {m["id"]: set(m.get("labelIds") or []) for m in messages}
        # Your own replies never sat in the inbox.
        back = [i for i, have in labels.items() if not {"SENT", "DRAFT"} & have] or list(labels)
        mine = [i for i, have in labels.items() if i not in back and AWAY & have and "SENT" in have]
        with session() as s:
            known, home = folders(s), _known(s, "INBOX").name
            sent = _known(s, "SENT").name if mine else home
        going = []
        for ids, to in ((back, home), (mine, sent)):
            copies: dict[str, list[imap_places.Place]] = {}
            for p in places(ids):
                copies.setdefault(p.id, []).append(p)
            # One is enough, and none where it's there already.
            going += [(imap_places.best(c, known), to) for c in copies.values() if all(p.folder != to for p in c)]
        try:
            self._move(going)
        except PartlyMoved as e:
            raise e.why from e
        return back

    def label(self, ids: list[str], add: list[str], remove: list[str]) -> dict[str, str]:
        with _one_at_a_time():
            return self._label(ids, add, remove)

    def _label(self, ids: list[str], add: list[str], remove: list[str]) -> dict[str, str]:
        with session() as s:
            # Afresh, since a folder thrown away a moment ago would take the email with it.
            known = folders(s, fresh=True)
            by_label = {f.label: f.name for f in known.values() if not f.kind}
            if add:
                goal, leaving = by_label.get(add[-1]), None
                if not goal:
                    imap_places.forget_folders()
                    raise FolderGone(f"{s.name} API 404: That folder isn't there any more")
            else:
                # Taken out of a folder, and put in none.
                goal, leaving = _known(s, "ARCHIVE").name, {by_label.get(x) for x in remove}
            stay = {f.name for f in known.values() if f.kind in ("SENT", "DRAFT")}
            away = {f.name for f in known.values() if f.kind in AWAY}
            inbox = _known(s, "INBOX").name
        copies: dict[str, list[imap_places.Place]] = {}
        for p in places(ids):
            copies.setdefault(p.id, []).append(p)
        going = []
        for some in copies.values():
            # A copy that was thrown away stays so, unless there is no other.
            some = [p for p in some if p.folder not in away] or some[:1]
            already = any(p.folder == goal for p in some)
            # In the folder already, it still has to leave the inbox. Two there are better than one lost.
            going += [(p, goal) for p in some if p.folder not in stay and (leaving is None or p.folder in leaving)
                      and (not already or p.folder == inbox)]
        return self._move(going)

    def send(self, message: EmailMessage, thread_id: str | None = None, answering: str | None = None,
             small: bool = False) -> dict:
        how = imap_server.way()
        address = (connected.get(gdrive.current()) or {}).get("email") or how.smtp.user
        if not message["From"]:
            message["From"] = address
        if not message["Date"]:
            message["Date"] = formatdate(localtime=False)
        if not message["Message-ID"]:
            message["Message-ID"] = make_msgid(domain=address.rpartition("@")[2] or None)
        message_id = next(iter(rfc822.message_ids(str(message["Message-ID"]))), "")
        if thread_id:
            with transaction() as c:
                # Its place in the conversation, also for whoever's server forgets to say.
                imap_places.is_in(c, message_id, imap_places.now_part_of(thread_id))
        # Worked out before, as nothing may go wrong after.
        ref = _ref_of(message, thread_id)
        smtp.send(how, imap_server.password(), message)
        # It has gone. Whatever happens from here on, it mustn't look as if it hadn't, or it would be sent again.
        try:
            return _keep_copy(message, message_id)
        except Exception:
            log.warning("imap: an email was sent, but no copy could be put in Sent", exc_info=True)
        return ref

    # ---------- the search index ----------

    def _to_read(self, left_out: set[str]) -> list[Folder]:
        """The folders whose mail is worth finding in a search."""
        with session() as s:
            return [f for f in folders(s, fresh=True).values() if f.kind not in NOT_READ and f.label not in left_out]

    def _look_everywhere(self) -> None:
        with session() as s:
            every = list(folders(s).values())
        # The inbox first, as that is what people look at.
        for f in sorted(every, key=lambda f: f.kind != "INBOX"):
            whole = False
            while not whole:
                with session() as s:
                    try:
                        whole = look(s, f.name, A_TURN, rest=True)
                        imap_places.couldnt_read(f.name, None)
                    except FolderGone:
                        whole = True
                        imap_places.couldnt_read(f.name, None)
                    except (exceptions.IMAPClientError, gdrive.DriveError) as e:
                        # One folder the server won't show doesn't stop the rest. A lost connection does.
                        if isinstance(e, exceptions.IMAPClientAbortError) or f.kind == "INBOX":
                            raise
                        log.info("imap: a folder can't be read: %s", type(e).__name__)
                        imap_places.couldnt_read(f.name, e)
                        whole = True

    def scan(self, state: State, left_out: set[str]) -> Iterator[Page]:
        read = [f.name for f in self._to_read(left_out)]
        self._look_everywhere()
        with connect() as c:
            c.execute("BEGIN")
            marker = _last(c)
            ids = [r["id"] for r in c.execute(
                """SELECT id, max(at) AS at FROM mail_places WHERE account = ? AND deleted = 0
                   AND folder IN (SELECT value FROM json_each(?)) GROUP BY id ORDER BY at DESC""", (gdrive.current(), json.dumps(read)))]
        for start in range(0, len(ids), 500):
            yield Page(ids[start:start + 500])
        if not imap_places.all_seen():
            with connect() as c:
                yield Page([r["id"] for r in c.execute("SELECT id FROM gmail_messages WHERE account = ?", (gdrive.current(),))], read=False)
        yield Page([], marker=json.dumps({"n": marker, "folders": sorted(read)}))

    def _gone(self, read: list[str]) -> bool:
        with connect() as c:
            return bool(c.execute(
                """SELECT 1 FROM gmail_messages WHERE account = ? AND id NOT IN (SELECT id FROM mail_places WHERE account = ?
                   AND deleted = 0 AND folder IN (SELECT value FROM json_each(?))) LIMIT 1""",
                (gdrive.current(), gdrive.current(), json.dumps(read))).fetchone())

    def changes(self, since: str, left_out: set[str]) -> Changes:
        try:
            kept = json.loads(since)
            after, before = int(kept["n"]), {str(f) for f in kept["folders"]}
        except (ValueError, TypeError, KeyError) as e:
            raise TooOld from e
        read = [f.name for f in self._to_read(left_out)]
        self._look_everywhere()
        if self._gone(read):
            # Moved by another app from a folder not read yet to one that was, it's in neither. A second look finds it.
            self._look_everywhere()
        with connect() as c:
            c.execute("BEGIN")
            marker = _last(c)
            there = {r["id"]: r["n"] for r in c.execute(
                """SELECT id, max(n) AS n FROM mail_places WHERE account = ? AND deleted = 0
                   AND folder IN (SELECT value FROM json_each(?)) GROUP BY id""", (gdrive.current(), json.dumps(read)))}
            # A folder that has just become one to read has mail in it from long before.
            joined = {r["id"] for r in c.execute(
                "SELECT id FROM mail_places WHERE account = ? AND deleted = 0 AND folder IN (SELECT value FROM json_each(?))",
                (gdrive.current(), json.dumps([f for f in read if f not in before])))}
            stored = {r["id"] for r in c.execute("SELECT id FROM gmail_messages WHERE account = ?", (gdrive.current(),))}
        wanted = {i: True for i, n in there.items() if (n > after or i in joined) and i not in stored}
        elsewhere = {r["id"] for r in _rows("deleted = 0", what="id")}
        # In a list that isn't read, it has left the index. In none at all, it may still turn up.
        sure = imap_places.all_seen()
        wanted.update({i: False for i in stored if i not in there and (sure or i in elsewhere)})
        # Those that have come since, or gone, need no more asking, and nor do those given up on.
        waiting = {i: at for i, at in connected.waiting().items()
                   if i in there and i not in stored and at > time.time() - 2 * abs(connected.WAIT_FOR)}
        connected.still_waiting(waiting)
        wanted.update(dict.fromkeys(waiting, True))
        return Changes(wanted, json.dumps({"n": marker, "folders": sorted(read)}))

    def ids_in(self, label_id: str) -> set[str]:
        whole = False
        name = None
        while not whole:
            with session() as s:
                name = next((f.name for f in folders(s).values() if f.label == label_id), None)
                if not name:
                    return set()
                whole = look(s, name, A_TURN, rest=True)
        return {r["id"] for r in _rows("folder = ?", name, what="id")}

    # ---------- the rest ----------

    def link(self, thread_id: str, address: str) -> str:
        return connected.link(thread_id)

    def explain(self, message: str) -> dict:
        def said(text: str, reconnect: bool = False) -> dict:
            return {"text": text, "link": None, "reconnect": reconnect}

        name = self.name
        if connected.SIGNED_OUT.search(message):
            return said(message, reconnect=True)
        if re.search(r"API 429\b", message):
            return said(f"{name} asked Harbour to slow down. It carries on by itself in a few minutes, from where it got to.")
        if gdrive.UNREACHABLE.search(message) or re.search(r"API 50\d\b", message):
            return said(f"Couldn't reach {name}. Harbour tries again by itself in a few minutes.")
        return said(gdrive.plain(message))


# ---------- small helpers ----------


def _rows(where: str, *values, what: str = "*") -> list:
    with connect() as c:
        return c.execute(f"SELECT {what} FROM mail_places WHERE account = ? AND {where}", (gdrive.current(), *values)).fetchall()


def _refs(rows: Iterable) -> list[Ref]:
    return list({r["id"]: {"id": r["id"], "threadId": r["thread"]} for r in rows}.values())


def _last(c) -> int:
    """The last place given out, whichever have gone since."""
    row = c.execute("SELECT seq FROM sqlite_sequence WHERE name = 'mail_places'").fetchone()
    return row["seq"] if row else 0


def _many() -> int | None:
    with connect() as c:
        return c.execute("SELECT sum(many) FROM mail_folders WHERE account = ?", (gdrive.current(),)).fetchone()[0]


def _joined(was: dict[str, list[str]]) -> dict[str, str]:
    # No folder's name has a line break in it.
    return {i: "\n".join(names) for i, names in was.items()}


def _merged(first: dict[str, str], then: dict[str, str]) -> dict[str, str]:
    """The folders emails were in, from two goes at moving them. Each copy counts, as each goes back to its own."""
    return {i: "\n".join(filter(None, (first.get(i), then.get(i)))) for i in {**first, **then}}


def _known(s: Session, kind: str) -> Folder:
    if found := of_kind(s, kind):
        return found
    raise gdrive.DriveError(f"{s.name} API 409: This mailbox has no {CALLED.get(kind, kind)} folder yet. Harbour can make one: "
                            "see the account in Settings, under Connections")


def _status(s: Session, name: str, asked: list[str]) -> dict:
    try:
        # Of the folder that is open, some answer with what they said last time.
        if s.client._imap.state == "SELECTED":
            s.client.unselect_folder() if s.client.has_capability("UNSELECT") else s.client.noop()
        return s.client.folder_status(name, asked)
    except exceptions.IMAPClientAbortError:
        raise
    except exceptions.IMAPClientError as e:
        if name.upper() == "INBOX":
            raise
        log.debug("imap: no status of a folder: %s", e)
        return {}


def _labels(rows: list, known: dict[str, Folder]) -> list[str]:
    """Where an email is and how it's marked, from every copy of it."""
    where = [known[r["folder"]] for r in rows if r["folder"] in known]
    kinds = [f.kind or f.label for f in where]
    if any(k not in AWAY for k in kinds):
        # With a copy in the trash and another in a folder, it isn't in the trash.
        kinds = [k for k in kinds if k not in AWAY]
    found = list(dict.fromkeys(kinds))
    if any(r["draft"] for r in rows) and not {"INBOX", "SENT", "DRAFT"} & set(found):
        found.append("DRAFT")
    if any(r["mine"] for r in rows) and not {"INBOX", "SENT", "DRAFT"} & set(found):
        # In the trash or a folder, it's still yours.
        found.append("SENT")
    if any(not r["seen"] for r in rows):
        found.append("UNREAD")
    if any(r["starred"] for r in rows):
        found.append("STARRED")
    return found


def _marked(sure: list[imap_places.Place], read: bool | None, starred: bool | None) -> None:
    with transaction() as c:
        for column, on in (("seen", read), ("starred", starred)):
            if on is not None:
                c.executemany(f"UPDATE mail_places SET {column} = ? WHERE n = ?", [(int(on), p.n) for p in sure])


# ---------- reading emails ----------


# Bytes of a file asked for at a time, so a slow line isn't taken for a server that has stopped.
A_PIECE = 4_000_000


def _piece_by_piece(s: Session, uid: int, number: str) -> bytes | None:
    found, start = [], 0
    while start <= imap_server.LARGEST:
        answer = s.client.fetch([uid], [f"BODY.PEEK[{number}]<{start}.{A_PIECE}>"]).get(uid) or {}
        name, content = next(((k, v) for k, v in answer.items() if isinstance(k, bytes) and k.startswith(f"BODY[{number}]".encode())), (b"", None))
        if content is None:
            # Nothing after the end is a way to say it was the end.
            return b"".join(found) if found else None
        if b"<" not in name:
            # All of it, whatever was asked.
            return content
        found.append(content)
        start += len(content)
        if len(content) < A_PIECE:
            return b"".join(found)
    return None


LOOK_FOR = 8


def _find_moved(s: Session, ids: Iterable[str]) -> None:
    """Look for emails that aren't where they were: first where mail mostly goes, then everywhere."""
    missing = set(ids)
    if missing - {p.id for p in places(missing)}:
        _look_where_mail_goes(s, set())
    began = time.monotonic()
    for f in folders(s).values():
        # Someone waits for this, and there may be hundreds.
        if not missing - {p.id for p in places(missing)} or time.monotonic() - began > LOOK_FOR:
            return
        if not f.kind:
            with contextlib.suppress(FolderGone):
                look(s, f.name, NEWEST)


def _surely_at(s: Session, message_id: str) -> Iterator[tuple[str, int]]:
    """Each copy of an email that is where it's thought to be, with its folder open."""
    tried: set[int] = set()
    for again in (False, True):
        copies = [p for p in places([message_id]) if p.n not in tried]
        for folder, some in by_folder(copies):
            tried |= {p.n for p in some}
            try:
                yield from ((folder, p.uid) for p in imap_places.surely(s, folder, some, change=False))
            except FolderGone:
                continue
        if not again:
            # Moved by another app since. It is looked for where mail goes.
            _look_where_mail_goes(s, {p.folder for p in copies})


def _look_where_mail_goes(s: Session, also: set[str]) -> None:
    for f in folders(s).values():
        if f.kind or f.name in also:
            with contextlib.suppress(FolderGone):
                look(s, f.name, NEWEST)


def _read(s: Session, ids: list[str], full: bool, again: bool = True) -> dict[str, dict]:
    """Emails in Harbour's shape, by id, without any that have gone."""
    known = folders(s)
    copies: dict[str, list[imap_places.Place]] = {}
    for p in places(ids):
        copies.setdefault(p.id, []).append(p)
    parts: dict[str, tuple[bytes, rfc822.Part]] = {}
    for folder, some in by_folder(imap_places.best(c, known) for c in copies.values()):
        try:
            told = open_folder(s, folder)
        except FolderGone:
            continue
        there = [p for p in some if p.validity == told[b"UIDVALIDITY"]]
        if there:
            parts.update(_fetched(s, there, full))
    missing = [i for i in ids if i not in parts]
    if missing and again:
        folders_of = {p.folder for i in missing for p in copies.get(i, [])}
        if folders_of:
            _look_where_mail_goes(s, folders_of)
            return {**_in_shape(parts, known), **_read(s, missing, full, again=False)}
    return _in_shape(parts, known)


def _in_shape(parts: dict[str, tuple[bytes, rfc822.Part]], known: dict[str, Folder]) -> dict[str, dict]:
    rows: dict[str, list] = {}
    for r in _rows("deleted = 0 AND id IN (SELECT value FROM json_each(?))", json.dumps(list(parts))):
        rows.setdefault(r["id"], []).append(r)
    made = {}
    # Of a server that isn't known, only what it wrote above everything else is surely its own.
    checks = imap_server.checks_senders()
    for i, (header, whole) in parts.items():
        if i not in rows:
            continue
        sent = rfc822.headers_of(header)
        shown = rfc822.shown(sent if checks else rfc822.unchecked(sent))
        labels = _labels(rows[i], known)
        if is_selling(rfc822.words(rfc822.first(sent, "subject"))[:1000], _is_bulk(sent)):
            labels.append(PROMOTIONS)
        payload = whole.in_shape()
        payload["headers"] = [*shown, *payload["headers"]]
        if "parts" not in payload:
            # An email that is one part is kept as one in a cover, as the rest are, so its own headers stay apart.
            payload = {"partId": "", "mimeType": "multipart/mixed", "filename": "", "headers": shown, "body": {"size": 0},
                       "parts": [whole.in_shape()]}
        made[i] = {"id": i, "threadId": rows[i][0]["thread"], "labelIds": labels, "snippet": _glimpse(whole), "strict": True,
                   "internalDate": str(rows[i][0]["at"] * 1000), "payload": payload}
    return made


def _by_the_list(ids: list[str], note: str) -> dict[str, dict]:
    """Emails that can't be read, as far as the list of their folder tells."""
    with session() as s:
        known = folders(s)
    rows: dict[str, list] = {}
    for r in _rows("deleted = 0 AND id IN (SELECT value FROM json_each(?))", json.dumps(ids)):
        rows.setdefault(r["id"], []).append(r)
    return {i: {"id": i, "threadId": some[0]["thread"], "labelIds": _labels(some, known), "snippet": "",
                "internalDate": str(some[0]["at"] * 1000),
                "payload": {"partId": "", "mimeType": "multipart/mixed", "filename": "", "body": {"size": 0},
                            "headers": [{"name": k, "value": some[0][v]} for k, v in (("From", "sender"), ("To", "people"), ("Subject", "subject"))],
                            "parts": [{"partId": "1", "mimeType": "text/plain", "filename": "", "headers": [],
                                       "body": rfc822.data(note.encode())}]}}
            for i, some in rows.items()}


def _add_note(message: dict, note: str) -> None:
    def every(part: dict) -> Iterator[dict]:
        yield part
        for child in part.get("parts") or []:
            yield from every(child)

    done: set[str] = set()
    for part in every(message["payload"]):
        if part["mimeType"] in ("text/plain", "text/html") and not part["filename"] and part["mimeType"] not in done and "data" in part["body"]:
            done.add(part["mimeType"])
            before = base64.urlsafe_b64decode(part["body"]["data"])
            after = f"<p><i>{html.escape(note)}</i></p>" if part["mimeType"] == "text/html" else f"\n\n{note}"
            part["body"] = rfc822.data(before + after.encode())


def _is_bulk(headers: list[tuple[str, str]]) -> bool:
    return bool(rfc822.first(headers, "list-unsubscribe") or rfc822.first(headers, "list-id")
                or rfc822.first(headers, "precedence").lower() in ("bulk", "list"))


def _glimpse(whole: rfc822.Part) -> str:
    texts = [p for p in whole.every() if p.is_text and p.mime != "text/calendar" and p.content]
    text = next((p for p in texts if p.mime == "text/plain"), next(iter(texts), None))
    if not text:
        return ""
    said = rfc822.in_utf8(rfc822.decoded((text.content or b"")[:200_000], text.encoding), text.params.get("charset", "")).decode("utf-8", "replace")
    if text.mime == "text/html":
        said = re.sub(r"<(style|script|head|title)\b.*?(?:</\1\s*>|$)", " ", said[:20_000], flags=re.IGNORECASE | re.DOTALL)
        said = re.sub(r"<[^>]{0,2000}(?:>|$)", " ", said)
        said = html.unescape(said)
    return " ".join(said[:2000].split())[:300]


def _fetched(s: Session, wanted: list[imap_places.Place], full: bool) -> dict[str, tuple[bytes, rfc822.Part]]:
    """The headers and words of emails in the open folder. One whose number now belongs to another is left out."""
    asked = ["FLAGS", "BODYSTRUCTURE", "BODY.PEEK[HEADER]", imap_places.KNOWN_BY]
    by_uid = {p.uid: p for p in wanted}
    try:
        answers = s.client.fetch(list(by_uid), asked)
    except exceptions.IMAPClientAbortError:
        raise
    except exceptions.IMAPClientError as e:
        imap_places.passing(e, s.name)
        if len(wanted) == 1:
            log.info("imap: a server couldn't say what an email is made of (%s)", type(e).__name__)
            return _fetched_whole(s, wanted[0])
        half = len(wanted) // 2
        return {**_fetched(s, wanted[:half], full), **_fetched(s, wanted[half:], full)}
    found: dict[str, tuple[bytes, rfc822.Part]] = {}
    texts: dict[tuple[str, ...], list[int]] = {}
    most, sizes = rfc822.MOST_TEXT if full else GLIMPSE, {}
    for uid, p in by_uid.items():
        answer = answers.get(uid) or {}
        if imap_places.id_in(answer) != p.id:
            continue
        header = answer.get(b"BODY[HEADER]") or b""
        if b"FLAGS" in answer:
            imap_places.set_marks(p.folder, p.validity, {uid: imap_places._flags(answer[b"FLAGS"])})
        try:
            whole = rfc822.from_structure(answer[b"BODYSTRUCTURE"])
        except (KeyError, TypeError, IndexError, ValueError, AttributeError):
            found.update(_fetched_whole(s, p))
            continue
        found[p.id] = (header, whole)
        words = [t for t in whole.every() if t.is_text]
        if not full:
            words = [t for t in words if t.mime == "text/plain"][:1] or [t for t in words if t.mime == "text/html"][:1]
        kept, written = [], 0
        for t in words:
            written += min(t.size, most)
            if len(kept) < MOST_WORDS and (written <= MOST_WRITTEN or not kept):
                kept.append(t)
            else:
                t.disposition, t.filename = "attachment", t.filename or f"Part {t.number}{'.html' if t.mime == 'text/html' else '.txt'}"
        sizes[uid] = min(written, MOST_WRITTEN)
        for start in range(0, len(kept), WORDS_AT_ONCE):
            texts.setdefault(tuple(t.number for t in kept[start:start + WORDS_AT_ONCE]), []).append(uid)
    entire: set[int] = set()
    for numbers, uids in texts.items():
        wanted_parts, answers = [f"BODY.PEEK[{n}]<0.{most}>" for n in numbers], {}
        for some_uids in _within(uids, sizes):
            answers.update(_texts(s, some_uids, wanted_parts))
        for uid in uids:
            if uid not in answers:
                # It can't be had a part at a time.
                found.pop(by_uid[uid].id, None)
                if uid not in entire:
                    entire.add(uid)
                    found.update(_fetched_whole(s, by_uid[uid]))
                continue
            if by_uid[uid].id not in found or uid in entire:
                continue
            whole = found[by_uid[uid].id][1]
            for part in whole.every():
                if part.number in numbers and not part.children:
                    start = f"BODY[{part.number}]".encode()
                    part.content = next((v for k, v in (answers.get(uid) or {}).items()
                                         if isinstance(k, bytes) and k.startswith(start) and isinstance(v, bytes)), b"")
    return found


def _within(uids: list[int], sizes: dict[int, int]) -> Iterator[list[int]]:
    """These emails, no more at a time than fits in one answer."""
    some: list[int] = []
    for uid in uids:
        if some and sum(sizes[u] for u in some) + sizes[uid] > MOST_ASKED:
            yield some
            some = []
        some.append(uid)
    if some:
        yield some


def _texts(s: Session, uids: list[int], asked: list[str]) -> dict[int, dict]:
    try:
        return s.client.fetch(uids, asked)
    except exceptions.IMAPClientError as e:
        imap_places.passing(e, s.name)
        if len(uids) == 1:
            return {}
        half = len(uids) // 2
        return {**_texts(s, uids[:half], asked), **_texts(s, uids[half:], asked)}


def _fetched_whole(s: Session, p: imap_places.Place) -> dict[str, tuple[bytes, rfc822.Part]]:
    try:
        size = (s.client.fetch([p.uid], ["RFC822.SIZE"]).get(p.uid) or {}).get(b"RFC822.SIZE", 0)
        if not size or size > MOST_WHOLE:
            return {}
        answer = s.client.fetch([p.uid], ["BODY.PEEK[]", imap_places.KNOWN_BY]).get(p.uid) or {}
    except exceptions.IMAPClientError as e:
        imap_places.passing(e, s.name)
        return {}
    content = answer.get(b"BODY[]")
    if not content or imap_places.id_in(answer) != p.id:
        return {}
    header, whole = rfc822.from_whole(content)
    return {p.id: (header, whole)}


# ---------- moving ----------


def _unfinished() -> dict[tuple, tuple[int, int]]:
    """Emails that were copied and may not have been taken out of where they were, and where in the other folder the copies are."""
    return tenant.state("imap_unfinished", dict)


@contextlib.contextmanager
def _one_at_a_time() -> Iterator[None]:
    """Hold the moving of this account's mail. Two at it with one email would each make a copy, and put it in two places."""
    lock = tenant.state("imap_moving", dict).setdefault(gdrive.current(), threading.RLock())
    if not lock.acquire(timeout=120):
        raise gdrive.DriveError(f"{imap_server.name()} API 503: Harbour is busy moving other emails. Try again in a moment")
    try:
        yield
    finally:
        lock.release()


# Some servers take a moment to show what has been moved to a folder.
A_MOMENT = 1


def _shift(source: str, goal: str, some: list[imap_places.Place], moved: Callable[[list[imap_places.Place]], None]) -> None:
    """Move emails from one folder to another, telling `moved` of those known to have arrived. Raises if any are left."""
    failed: gdrive.DriveError | None = None
    key = gdrive.current(), source, goal
    unfinished = _unfinished()
    whole = some
    before: dict[tuple[int, int], list[imap_places.Place]] = {}
    for p in some:
        if start := unfinished.get((*key, p.id)):
            before.setdefault(start, []).append(p)
    for start, copied in before.items():
        # A copy from an earlier try may be there. Another isn't wanted.
        came, stuck = _settled(source, goal, start, copied)
        moved(came)
        some = [p for p in some if p not in came and p not in stuck]
        for p in copied:
            if p not in stuck:
                unfinished.pop((*key, p.id), None)
    with session() as s:
        start = _next_in(s, goal)
        _finish(s, source)
        sure = imap_places.surely(s, source, some, change=True)
        if sure:
            if "MOVE" not in s.able:
                unfinished.update({(*key, p.id): start for p in sure})
            try:
                (s.client.move if "MOVE" in s.able else s.client.copy)([p.uid for p in sure], goal)
            except (exceptions.IMAPClientError, OSError) as e:
                failed = imap_server.trouble(e, s.name)
                # Lost after asking, it may have been done, and some of it may have been when the answer is no.
                s.broken = isinstance(e, (exceptions.IMAPClientAbortError, OSError))
        moves = "MOVE" in s.able
    came, stuck = _settled(source, goal, start, sure)
    if not failed and len(came) + len(stuck) < len(sure):
        time.sleep(A_MOMENT)
        # All of them again, as one copy mustn't stand for two emails that are the same.
        came, stuck = _settled(source, goal, start, sure)
    moved(came)
    for p in came:
        unfinished.pop((*key, p.id), None)
    left = _still_in(source, whole)
    unseen = [p for p in sure if p not in came and p not in left]
    if failed and (left or unseen):
        raise failed
    if moves:
        # Moved, the server says, and they have gone from here: there already, or not shown there yet.
        moved(unseen)
    if left:
        raise gdrive.DriveError(f"{imap_server.name()} API 500: {len(left)} of the emails didn't move. Try again")


def _still_in(source: str, asked: list[imap_places.Place]) -> list[imap_places.Place]:
    with session() as s:
        look(s, source, NEWEST)
    now = [p for p in places(p.id for p in asked) if p.folder == source]
    still, numbered = {(p.validity, p.uid) for p in now}, {p.validity for p in now}
    # Numbered again since, they are known only by what they say.
    return [p for p in asked if (p.validity, p.uid) in still
            or (now and p.validity not in numbered and any(p.id == q.id for q in now))]


def _settled(source: str, goal: str, start: tuple[int, int],
             asked: list[imap_places.Place]) -> tuple[list[imap_places.Place], list[imap_places.Place]]:
    """`_settle`, once more if the connection is lost on the way: only then is it known what came of the move."""
    if not asked:
        return [], []
    for last in (False, True):
        try:
            with session() as s:
                return _settle(s, source, goal, start, asked)
        except gdrive.DriveError as e:
            if last or not gdrive.UNREACHABLE.search(str(e)) and "API 503" not in str(e):
                raise
    raise AssertionError


def _marked_here(source: str, validity: int) -> dict[int, tuple[str, str]]:
    """The emails Harbour itself has marked to be taken out of a folder and hasn't seen go, and the folder their copy is in."""
    return tenant.state("imap_marked", dict).setdefault((gdrive.current(), source, validity), {})


def _take_out(s: Session, uids: list[int]) -> None:
    """Take these marked emails, and no others, out of the open folder, where a copy of each is elsewhere. One that can't be isn't left marked."""
    try:
        s.client.uid_expunge(uids)
    except exceptions.IMAPClientAbortError:
        raise
    except exceptions.IMAPClientError:
        s.client.remove_flags(uids, [b"\\Deleted"], silent=True)
        raise


def _finish(s: Session, source: str) -> None:
    """Take out what a lost connection left marked. Those very emails, only while they are still marked, and only if the copy
    is still there: otherwise the mark comes off, as this is the only one left."""
    kept = {validity: dict(ours) for (account, folder, validity), ours in list(tenant.state("imap_marked", dict).items())
            if (account, folder) == (gdrive.current(), source) and ours}
    if not kept:
        return
    copies: set[tuple[str, str]] = set()
    for goal in {goal for ours in kept.values() for _, goal in ours.values()}:
        with contextlib.suppress(FolderGone):
            look(s, goal, NEWEST)
            copies |= {(r["id"], goal) for r in _rows("folder = ? AND deleted = 0", goal, what="id")}
    validity = open_folder(s, source, change=True)[b"UIDVALIDITY"]
    ours = kept.get(validity, {})
    answers = imap_places.read_headers(s, list(ours)) if ours else {}
    # Done with, whatever comes of it, unless the connection goes again.
    marked = [u for u, (i, _) in ours.items() if imap_places.id_in(answers.get(u) or {}) == i
              and b"\\deleted" in {f.lower() for f in answers[u].get(b"FLAGS", ())}]
    try:
        if alone := [u for u in marked if ours[u] not in copies]:
            s.client.remove_flags(alone, [b"\\Deleted"], silent=True)
        if uids := [u for u in marked if ours[u] in copies]:
            _take_out(s, uids)
    except exceptions.IMAPClientAbortError:
        raise
    except exceptions.IMAPClientError:
        log.info("imap: emails marked before couldn't be taken out of a folder")
    for each in kept:
        _marked_here(source, each).clear()


def _next_in(s: Session, folder: str) -> tuple[int, int]:
    """The folder's validity, and the number the next email in it gets."""
    told = open_folder(s, folder)
    if told.get(b"UIDNEXT"):
        return told[b"UIDVALIDITY"], told[b"UIDNEXT"]
    there = s.client.search("ALL") if told.get(b"EXISTS") else []
    return told[b"UIDVALIDITY"], max(there, default=0) + 1


def _settle(s: Session, source: str, goal: str, start: tuple[int, int],
            asked: list[imap_places.Place]) -> tuple[list[imap_places.Place], list[imap_places.Place]]:
    """See which emails arrived, and where they were only copied, take those out of where they were. Returns those that
    moved, and those that are in both now."""
    look(s, goal, NEWEST)
    arrived: dict[str, int] = {}
    for r in _rows("folder = ? AND validity = ? AND uid >= ? AND deleted = 0", goal, *start, what="id"):
        arrived[r["id"]] = arrived.get(r["id"], 0) + 1
    came = []
    for p in asked:
        if arrived.get(p.id):
            arrived[p.id] -= 1
            came.append(p)
    if came and "MOVE" not in s.able:
        # Only what was copied, and only once its copy has been seen. Its number is checked again first.
        _finish(s, source)
        leaving = imap_places.surely(s, source, came, change=True)
        if leaving:
            uids = [p.uid for p in leaving]
            ours = _marked_here(source, leaving[0].validity)
            ours.update({p.uid: (p.id, goal) for p in leaving})
            try:
                try:
                    s.client.add_flags(uids, [b"\\Deleted"], silent=True)
                except exceptions.IMAPClientAbortError:
                    raise
                except exceptions.IMAPClientError:
                    # Some may have been.
                    s.client.remove_flags(uids, [b"\\Deleted"], silent=True)
                    raise
                _take_out(s, uids)
            except exceptions.IMAPClientAbortError:
                # It isn't known how far this got, which `_finish` sees to.
                raise
            except exceptions.IMAPClientError:
                ours.clear()
                raise
            ours.clear()
    look(s, source, NEWEST)
    still = {(p.folder, p.validity, p.uid) for p in places(p.id for p in came)}
    stuck = [p for p in came if (p.folder, p.validity, p.uid) in still]
    return [p for p in came if p not in stuck], stuck


# ---------- a copy of what was sent ----------


def _ref_of(message: EmailMessage, thread_id: str | None) -> dict:
    """What a sent email is called here, by its own headers."""
    told = rfc822.identity(rfc822.headers_of(smtp.as_sent(message, keep_bcc=True)))
    own = connected.short("message", told)
    message_id = next(iter(rfc822.message_ids(str(message["Message-ID"]))), "")
    thread = imap_places.now_part_of(thread_id) if thread_id else connected.short("thread", imap_places.hashed(message_id))
    connected.remember([(own, ""), (thread, "")])
    return {"id": own, "threadId": thread}


def _sent_already(s: Session, sent: Folder, ref: str) -> dict | None:
    look(s, sent.name, NEWEST)
    rows = _rows("folder = ? AND ref = ? ORDER BY n DESC", sent.name, ref)
    return {"id": rows[0]["id"], "threadId": rows[0]["thread"]} if rows else None


# Some servers put one there themselves, a moment later.
WAIT_FOR_COPY = 2


def _keep_copy(message: EmailMessage, message_id: str) -> dict:
    """Put a copy of an email just sent in Sent, unless the server has done so. Returns {id, threadId}."""
    ref, put = imap_places.hashed(message_id), False
    for attempt in (1, 2):
        try:
            with session() as s:
                sent = _known(s, "SENT")
                if found := _sent_already(s, sent, ref):
                    return found
                time.sleep(WAIT_FOR_COPY)
                if found := _sent_already(s, sent, ref):
                    return found
                content = smtp.as_sent(message, keep_bcc=True)
                with s.client.patiently(len(content)):
                    s.client.append(sent.name, content, (b"\\Seen",))
                put = True
                if found := _sent_already(s, sent, ref):
                    return found
                raise gdrive.DriveError(f"{s.name} API 500: the copy in Sent can't be found")
        except gdrive.DriveError:
            # Looked for again first, so there are never two.
            if put or attempt == 2:
                raise
    raise AssertionError


# ---------- searching ----------


def _like(value: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", value) + "%"


def _tests(q: query.Query, words_too: bool) -> tuple[str, list]:
    tests, values = [], []
    for column, wanted in (("sender", q.sender), ("people", q.to), ("subject", q.subject)):
        for value in wanted:
            tests.append(f"{column} LIKE ? ESCAPE '\\'")
            values.append(_like(value))
    for word in q.words if words_too else ():
        told = "subject LIKE ? ESCAPE '\\' OR sender LIKE ? ESCAPE '\\' OR people LIKE ? ESCAPE '\\'"
        values += [_like(word)] * 3
        if re.search(r"\w", word):
            told += (" OR id IN (SELECT g.id FROM items_fts f JOIN items i ON i.rowid = f.rowid JOIN gmail_messages g ON g.item_id = i.id"
                     " WHERE items_fts MATCH ? AND g.account = mail_places.account)")
            values.append('"' + word.replace('"', " ") + '"')
        tests.append(f"({told})")
    if q.files:
        tests.append("files = 1")
    if q.read is not None:
        tests.append(f"seen = {int(q.read)}")
    if q.starred:
        tests.append("starred = 1")
    if q.after:
        tests.append("at >= ?")
        values.append(int(q.after.timestamp()))
    if q.before:
        tests.append("at < ?")
        values.append(int(q.before.timestamp()))
    return "".join(f" AND {t}" for t in tests), values


def _asked(s: Session, folder: str, words: list[str]) -> set[int] | None:
    """The numbers of the emails in a folder with these words in them. None when the server can't say."""
    open_folder(s, folder)
    asked: list[str] = [part for w in words for part in ("TEXT", re.sub(r"[\x00-\x1f]+", " ", w))]
    try:
        return set(s.client.search(asked, None if all(w.isascii() for w in words) else "UTF-8"))
    except exceptions.IMAPClientError as e:
        imap_places.passing(e, s.name)
        log.info("imap: a server can't search for these words")
        return None


# ---------- folders Harbour needs ----------


def missing() -> list[str]:
    """What the folders are called that archiving, sending and the trash need and this mailbox hasn't got."""
    with session() as s:
        return [CALLED[kind] for kind in CALLED if not of_kind(s, kind)]


def make_missing() -> None:
    """Make those folders, which the person has asked for."""
    with session() as s:
        for kind, called in CALLED.items():
            if of_kind(s, kind):
                continue
            # Beside the ones that are there: some servers only allow them inside the inbox.
            listed = s.client.list_folders()
            inside = next((f"{n[:5]}{d.decode()}" for _, d, n in listed if d and n.upper().startswith(f"INBOX{d.decode()}")), "")
            outside = any(not n.upper().startswith("INBOX") for _, _, n in listed)
            s.client.create_folder(called if outside or not inside else f"{inside}{called}")
            with contextlib.suppress(exceptions.IMAPClientError):
                s.client.subscribe_folder(called if outside or not inside else f"{inside}{called}")
            imap_places.forget_folders()


# ---------- connecting and forgetting ----------


def connect_account(address: str, password: str, how: imap_server.Way) -> str:
    """Try an account out and, once both reading and sending work, keep it. Raises CantConnect."""
    imap_server.drop(imap_server.try_out(how, password))
    account = connected.account_id(imap_server.KIND, address.lower())
    with gdrive.using(account):
        imap_server.forget()
        kv_set(gdrive.key(imap_server.SETTINGS), how.kept())
    connected.add(account, "imap", address, how.name, {"password": password})
    with gdrive.using(account):
        imap_places.forget_folders()
    return account


def forget() -> None:
    """Remove the account in effect."""
    connected.remove(gdrive.current())
    imap_server.forget()
    imap_places.forget()


mailbox = Imap()
