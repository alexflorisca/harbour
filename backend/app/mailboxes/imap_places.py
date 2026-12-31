"""Harbour's own list of what is in an IMAP mailbox, and where.

IMAP knows an email only by its number in a folder, lists one folder at a time and keeps no conversations. So the few
lines that tell each email apart are kept here (`mail_places`), with a lasting id for each and the conversation it is in,
and brought up to date from the server a folder at a time (`look`).
"""

import base64
import hashlib
import json
import sqlite3
import threading
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from imapclient import exceptions

from .. import modules, tenant
from ..addresses import getaddresses
from ..db import connect, transaction
from ..importers import gdrive
from . import connected, rfc822
from .base import AWAY
from .imap_server import Busy, FolderGone, Session, at_once, trouble

FOLDERS_KEPT = 300
AT_ONCE = 500
# So many in a row that can't be read are the server's trouble, not theirs.
TOO_MANY_ODD = 10
# One it can't give is asked for again after this many seconds, then this many, and so on. Mostly the server had a bad moment.
ODD_FOR = (15, 60, 300, 1800, 6 * 3600)
# A folder that can't be read for longer than this has perhaps never been there to read.
HOPE_FOR = 24 * 3600
# As far back as a folder's emails are asked about again when the server can't say which changed.
RECHECKED = 1000
MARKS = {b"\\SENT": "SENT", b"\\TRASH": "TRASH", b"\\JUNK": "SPAM", b"\\DRAFTS": "DRAFT", b"\\ARCHIVE": "ARCHIVE"}
# Folders that show mail which is really in others.
SHOWS_OTHERS = {b"\\ALL", b"\\FLAGGED", b"\\IMPORTANT"}
CANT_OPEN = {b"\\NOSELECT", b"\\NONEXISTENT"}
# What they are called where the server doesn't say which is which.
NAMES = {
    "SENT": {"sent", "sent items", "sent messages", "sent mail", "sent-mail", "gesendet", "gesendete objekte", "gesendete elemente",
             "envoyés", "éléments envoyés", "messages envoyés", "enviados", "elementos enviados", "inviata", "posta inviata",
             "verzonden", "verzonden items", "skickat", "itens enviados"},
    "TRASH": {"trash", "deleted", "deleted items", "deleted messages", "bin", "papierkorb", "gelöscht", "gelöschte objekte",
              "gelöschte elemente", "corbeille", "éléments supprimés", "papelera", "elementos eliminados", "cestino", "prullenbak",
              "papperskorgen", "lixeira"},
    "SPAM": {"spam", "junk", "junk e-mail", "junk email", "junk mail", "bulk", "bulk mail", "spamverdacht", "spam-verdacht",
             "junk-e-mail", "courrier indésirable", "indésirables", "correo no deseado", "posta indesiderata", "ongewenste e-mail",
             "skräppost"},
    "DRAFT": {"drafts", "draft", "entwürfe", "brouillons", "borradores", "bozze", "concepten", "utkast", "rascunhos"},
    "ARCHIVE": {"archive", "archives", "archiv", "archivo", "archivio", "archief", "arkiv", "arquivo"},
}


@dataclass(frozen=True)
class Folder:
    name: str
    """What the server calls it."""
    shown: str
    kind: str | None

    @property
    def label(self) -> str:
        return f"Label_{hashlib.sha256(self.name.encode()).hexdigest()[:24]}"


@dataclass(frozen=True)
class Place:
    """One copy of an email."""

    n: int
    id: str
    folder: str
    validity: int
    uid: int


# ---------- folders ----------


def _kept() -> dict[str, tuple[float, dict[str, Folder]]]:
    return tenant.state("imap_folders", dict)


def forget_folders() -> None:
    _kept().pop(gdrive.current(), None)


def _times_forgotten() -> int:
    return tenant.state("imap_times_forgotten", dict).get(gdrive.current(), 0)


def _still_kept(times: int) -> None:
    """Disconnected or turned off while it was being read, what was read isn't to be kept after all."""
    if gdrive.current() not in connected.ids() or not gdrive.service_on("gmail") or times != _times_forgotten():
        raise gdrive.DriveError("This account isn't connected any more")


def forget() -> None:
    """Drop what is kept of the mailbox in effect."""
    account = gdrive.current()
    forget_folders()
    for about in ("imap_odd", "imap_unread"):
        kept = tenant.state(about, dict)
        for key in [k for k in list(kept) if k[0] == account]:
            kept.pop(key, None)
    # Whoever is reading it now has nothing more to write.
    tenant.state("imap_times_forgotten", dict)[account] = _times_forgotten() + 1
    while True:
        # A few at a time, so other saves aren't held up for long.
        with transaction() as c:
            if not c.execute("DELETE FROM mail_places WHERE n IN (SELECT n FROM mail_places WHERE account = ? LIMIT 5000)",
                             (account,)).rowcount:
                break
    with transaction() as c:
        c.execute("DELETE FROM mail_folders WHERE account = ?", (account,))
        c.execute("DELETE FROM mail_refs WHERE account = ?", (account,))


def _sorted_out(listed: list[tuple]) -> dict[str, Folder]:
    marked: dict[str, str] = {}
    usable: list[tuple[str, str]] = []
    for flags, delimiter, name in listed:
        flags = {f.upper() for f in flags}
        name = name if isinstance(name, str) else str(name)
        if flags & (SHOWS_OTHERS | CANT_OPEN):
            continue
        usable.append((name, (delimiter or b"").decode("utf-8", "replace")))
        kind = next((kind for mark, kind in MARKS.items() if mark in flags), None)
        if name.upper() == "INBOX":
            marked[name] = "INBOX"
        elif kind and kind not in marked.values():
            marked[name] = kind

    def bare(name: str, delimiter: str) -> str:
        # Some servers keep every folder inside the inbox.
        return name[6:] if delimiter and name.upper().startswith(f"INBOX{delimiter}") else name

    for kind, names in NAMES.items():
        if kind not in marked.values():
            named = [name for name, delimiter in usable if name not in marked and bare(name, delimiter).lower() in names]
            if named:
                # The one most used is anyone's guess: the first is the same each time.
                marked[sorted(named, key=len)[0]] = kind
    found = {}
    for name, delimiter in usable:
        kind = marked.get(name)
        if not kind and delimiter:
            # A folder that was thrown away, with what's in it.
            above = name
            while not kind and delimiter in above:
                above = above.rpartition(delimiter)[0]
                kind = marked.get(above) if marked.get(above) in {"TRASH", "SPAM"} else None
        shown = bare(name, delimiter)
        found[name] = Folder(name, shown.replace(delimiter, "/") if delimiter else shown, kind)
    return found


def folders(s: Session, fresh: bool = False) -> dict[str, Folder]:
    """Every folder, by name."""
    kept = _kept().get(gdrive.current())
    if kept and not fresh and time.monotonic() - kept[0] < FOLDERS_KEPT:
        return kept[1]
    found = _sorted_out(s.client.list_folders())
    if not any(f.kind == "INBOX" for f in found.values()):
        # Every mailbox has one. A list without it isn't to be believed.
        raise gdrive.DriveError(f"{s.name} API 503: it didn't list the folders")
    _kept()[gdrive.current()] = (time.monotonic(), found)
    for about in ("imap_odd", "imap_unread"):
        for key in [k for k in list(tenant.state(about, dict)) if k[0] == gdrive.current() and k[1] not in found]:
            tenant.state(about, dict).pop(key, None)
    with transaction() as c:
        # Folders that have gone take what was in them along. It's found again where it went.
        for (name,) in c.execute("SELECT folder FROM mail_folders WHERE account = ?", (gdrive.current(),)).fetchall():
            if name not in found:
                c.execute("DELETE FROM mail_places WHERE account = ? AND folder = ?", (gdrive.current(), name))
                c.execute("DELETE FROM mail_folders WHERE account = ? AND folder = ?", (gdrive.current(), name))
    return found


def of_kind(s: Session, kind: str) -> Folder | None:
    for fresh in (False, True):
        if found := next((f for f in folders(s, fresh).values() if f.kind == kind and _is_top(f, s)), None):
            return found
    return None


def _is_top(folder: Folder, s: Session) -> bool:
    """Whether this is the trash itself, say, and not a folder in it."""
    return not any(folder.name != f.name and folder.name.startswith(f.name) and f.kind == folder.kind
                   for f in folders(s).values())


# ---------- conversations ----------


def hashed(message_id: str) -> str:
    return base64.b32encode(hashlib.sha256(message_id.encode("utf-8", "replace")).digest()[:15]).decode().lower()


def now_part_of(thread: str) -> str:
    """The conversation an id stands for, which may have been joined to another since."""
    with connect() as c:
        return _now_part_of(c, thread)


def _now_part_of(c: sqlite3.Connection, thread: str) -> str:
    for _ in range(20):
        row = c.execute("SELECT thread FROM mail_refs WHERE account = ? AND ref = ?", (gdrive.current(), f"={thread}")).fetchone()
        if not row:
            break
        thread = row["thread"]
    return thread


def _join(c: sqlite3.Connection, one: str, other: str) -> str:
    """Two conversations turn out to be one: the later joins the earlier. Returns the one that stays."""
    account = gdrive.current()
    began = {t: c.execute("SELECT min(at) FROM mail_places WHERE account = ? AND thread = ?", (account, t)).fetchone()[0] or 0
             for t in (one, other)}
    # One with no emails yet has nothing hanging on it.
    gone, stays = (one, other) if (began[one] or 1 << 60) > (began[other] or 1 << 60) else (other, one)
    c.execute("UPDATE mail_places SET thread = ? WHERE thread = ? AND account = ?", (stays, gone, account))
    c.execute("UPDATE mail_refs SET thread = ? WHERE thread = ? AND account = ?", (stays, gone, account))
    c.execute("INSERT OR REPLACE INTO mail_refs (account, ref, thread) VALUES (?, ?, ?)", (account, f"={gone}", stays))
    c.execute("DELETE FROM mail_refs WHERE account = ? AND ref = ?", (account, f"={stays}"))
    c.execute("UPDATE gmail_messages SET thread_id = ? WHERE thread_id = ?", (stays, gone))
    c.execute("UPDATE task_watch SET thread_id = ? WHERE thread_id = ?", (stays, gone))
    modules.mail_joined(c, gone, stays)
    return stays


def _conversation_of(c: sqlite3.Connection, own: str, mentions: list[str], otherwise: str) -> str:
    """The conversation of an email, by its own Message-ID and those of the emails it answers, oldest first. Only the
    nearest of those that is known counts: anyone can mention anything, and two conversations aren't to be made one by it."""
    account = gdrive.current()
    # The first and the last few say it all, however long the list.
    refs = list(dict.fromkeys([*mentions[:1], *mentions[-10:]]))
    asked = [r for r in (own, *refs) if r]
    known = {r["ref"]: r["thread"] for r in c.execute(
        f"SELECT ref, thread FROM mail_refs WHERE account = ? AND ref IN ({','.join('?' * len(asked))})", (account, *asked))}
    mine, theirs = known.get(own), next((known[r] for r in reversed(refs) if r in known), None)
    if mine and theirs and mine != theirs and not c.execute(
            "SELECT 1 FROM mail_places WHERE account = ? AND ref = ?", (account, own)).fetchone():
        # An answer to this email came first, before it was known what this one answers.
        mine = _join(c, mine, theirs)
    thread = mine or theirs or _now_part_of(c, connected.short("thread", (refs or [own or otherwise])[0]))
    c.executemany("INSERT OR IGNORE INTO mail_refs (account, ref, thread) VALUES (?, ?, ?)", [(account, r, thread) for r in asked])
    return thread


def is_in(c: sqlite3.Connection, message_id: str, thread: str) -> None:
    """Say which conversation an email about to be sent belongs to."""
    c.execute("INSERT OR IGNORE INTO mail_refs (account, ref, thread) VALUES (?, ?, ?)", (gdrive.current(), hashed(message_id), thread))


# ---------- reading a folder's list ----------


def _me() -> str:
    return ((connected.get(gdrive.current()) or {}).get("email") or "").lower()


def _flags(flags: Iterable[bytes]) -> tuple[int, int, int, int]:
    have = {f.lower() for f in flags if isinstance(f, bytes)}
    return tuple(int(f in have) for f in (b"\\seen", b"\\flagged", b"\\draft", b"\\deleted"))  # type: ignore[return-value]


KNOWN_BY = f"BODY.PEEK[HEADER.FIELDS ({rfc822.KNOWN_BY})]"


def _id_in(answer: dict) -> tuple[str, list[tuple[str, str]]]:
    """Which email an answer is about, with the headers that say so. Always from these few, as the server picks them out:
    in all of them together, one that is badly made can hide the rest."""
    said = next((v for k, v in answer.items() if isinstance(k, bytes) and k.startswith(b"BODY[HEADER.FIELDS") and isinstance(v, bytes)), None)
    if said is None:
        return "", []
    headers = rfc822.headers_of(said)
    return connected.short("message", rfc822.identity(headers)), headers


def id_in(answer: dict) -> str:
    return _id_in(answer)[0]


def passing(e: Exception, who: str) -> None:
    """Raise what a server said about an email when it is about the server: that isn't the email's fault, and it can be read later."""
    if isinstance(e, exceptions.IMAPClientAbortError):
        raise e
    said = trouble(e, who)
    # An error of its own is what some say of an email that is broken on their disk.
    if isinstance(said, Busy) and "SERVERBUG" not in str(said).upper():
        raise said from e


def _store(folder: str, validity: int, read: dict[int, dict], times: int) -> None:
    account, me = gdrive.current(), _me()
    rows = []
    for uid, answer in read.items():
        if b"FLAGS" not in answer:
            continue
        ours, headers = _id_in(answer)
        if not ours:
            continue
        # All of this first, as nobody else can save anything during what comes after.
        told = rfc822.identity(headers)
        own = next(map(hashed, rfc822.message_ids(rfc822.first(headers, "message-id"))), "")
        mentions = [hashed(i) for i in (*rfc822.message_ids(rfc822.first(headers, "references")),
                                        *rfc822.message_ids(rfc822.first(headers, "in-reply-to"))[:1])]
        sender = rfc822.people(rfc822.first(headers, "from"))[:300]
        rows.append((rfc822.arrived(headers, answer.get(b"INTERNALDATE")), uid, ours, told, own, [m for m in mentions if m != own], (
            *_flags(answer[b"FLAGS"]), int("multipart/mixed" in rfc822.first(headers, "content-type").lower()),
            # Anyone can write it as who an email is from, but one that was delivered here says how it came.
            int(bool(me) and not rfc822.first(headers, "received") and me in [a.lower() for _, a in getaddresses([sender])]), sender,
            rfc822.people(", ".join(filter(None, (rfc822.first(headers, "to"), rfc822.first(headers, "cc")))))[:2000],
            rfc822.words(rfc822.first(headers, "subject"))[:500])))
    connected.remember((r[2], "") for r in rows)
    threads = set()
    with transaction() as c:
        _still_kept(times)
        # The oldest first, so each finds the one it answers.
        for at, uid, ours, told, own, mentions, rest in sorted(rows, key=lambda r: r[:2]):
            thread = _conversation_of(c, own, mentions, told)
            threads.add(thread)
            c.execute(
                """INSERT OR IGNORE INTO mail_places (account, folder, validity, uid, id, thread, ref, at, seen, starred, draft,
                       deleted, files, mine, sender, people, subject)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (account, folder, validity, uid, ours, thread, own, at, *rest))
        # Outside the loop, as conversations are joined in it.
        c.executemany("INSERT OR IGNORE INTO mail_ids (id, theirs, account) VALUES (?, '', ?)", [(t, account) for t in threads])


def read_headers(s: Session, uids: list[int]) -> dict[int, dict]:
    """What the server says of these. One it can't read itself is left out, and the rest go on."""
    odd: list[int] = []

    def ask(some: list[int]) -> dict[int, dict]:
        try:
            return s.client.fetch(some, ["FLAGS", "INTERNALDATE", KNOWN_BY])
        except exceptions.ProtocolError:
            raise
        except exceptions.IMAPClientError as e:
            passing(e, s.name)
            if len(some) == 1:
                odd.extend(some)
                return {}
            half = len(some) // 2
            for part in (some[:half], some[half:]):
                found.update(ask(part))
            return {}

    found: dict[int, dict] = {}
    found.update(ask(uids))
    if len(odd) >= TOO_MANY_ODD and not found:
        raise gdrive.DriveError(f"{s.name} API 503: it won't say what is in a folder just now")
    return found


def open_folder(s: Session, name: str, change: bool = False) -> dict:
    """Go to a folder, only to read it unless `change`."""
    try:
        told = s.client.select_folder(name, readonly=not change)
    except exceptions.IMAPClientAbortError:
        raise
    except exceptions.IMAPClientError as e:
        said = trouble(e, s.name)
        if isinstance(said, FolderGone) or not s.client.folder_exists(name):
            forget_folders()
            raise FolderGone(f"{s.name} API 404: That folder isn't there any more") from e
        raise said from e
    if not told.get(b"UIDVALIDITY"):
        raise gdrive.DriveError(f"{s.name} API 400: this server doesn't number its emails in a way Harbour can rely on")
    return told


def _odd(folder: str, validity: int) -> dict[int, tuple[float, int]]:
    """The emails in a folder that the server couldn't give, until when they aren't asked for, and how often they were."""
    return tenant.state("imap_odd", dict).setdefault((gdrive.current(), folder, validity), {})


def overdue(folder: str, validity: int) -> list[int]:
    """Those of them it is time to ask for again."""
    now = time.time()
    return sorted(uid for uid, (until, _) in list(_odd(folder, validity).items()) if until < now)


def couldnt_read(folder: str, why: Exception | None) -> None:
    """Remember that a folder can't be read, or that it can after all."""
    since = tenant.state("imap_unread", dict)
    if why:
        since.setdefault((gdrive.current(), folder), time.monotonic())
    else:
        since.pop((gdrive.current(), folder), None)


def all_seen() -> bool:
    """Whether an email that is in none of the lists has really gone. It may be in a folder that couldn't be read just now,
    or be one that the server couldn't give."""
    me, now = gdrive.current(), time.monotonic()
    if any(account == me and now - since < HOPE_FOR for (account, _), since in list(tenant.state("imap_unread", dict).items())):
        return False
    return not any(account == me and any(times < len(ODD_FOR) for _, times in list(odd.values()))
                   for (account, _, _), odd in list(tenant.state("imap_odd", dict).items()))


def look(s: Session, name: str, most: int | None = None, rest: bool = False) -> bool:
    """Bring the list of a folder up to date, reading at most this many emails that are new to it, the newest first.
    `rest` is for whoever goes on until all of it is known. Returns whether it is."""
    # Two at it at once would each take what the other has just found for something that has gone.
    with tenant.state("imap_looking", dict).setdefault((gdrive.current(), name), threading.RLock()):
        return _look(s, name, most, rest)


def _look(s: Session, name: str, most: int | None, rest: bool) -> bool:
    account, times = gdrive.current(), _times_forgotten()
    told = open_folder(s, name)
    validity, following, many = told[b"UIDVALIDITY"], told.get(b"UIDNEXT", 0), told.get(b"EXISTS", 0)
    changed = told.get(b"HIGHESTMODSEQ", 0) if s.tracks else 0
    with transaction() as c:
        # Every number in it was made void: what is there is matched again, by what it says.
        c.execute("DELETE FROM mail_places WHERE account = ? AND folder = ? AND validity != ?", (account, name, validity))
        c.execute("DELETE FROM mail_folders WHERE account = ? AND folder = ? AND validity != ?", (account, name, validity))
        was = c.execute("SELECT * FROM mail_folders WHERE account = ? AND folder = ?", (account, name)).fetchone()
        known = {r["uid"] for r in c.execute("SELECT uid FROM mail_places WHERE account = ? AND folder = ?", (account, name))}
    for key in [k for k in list(tenant.state("imap_odd", dict)) if k[:2] == (account, name) and k[2] != validity]:
        tenant.state("imap_odd", dict).pop(key, None)
    odd, again = _odd(name, validity), set(overdue(name, validity))
    same = was and was["next"] == following and was["many"] == many
    if same and not again and changed and was["changed"] == changed and (was["whole"] or (most is not None and not rest)):
        return bool(was["whole"])
    if same and was["whole"] and following:
        there = known
    else:
        # What is known was read before this list, so whatever isn't in it has left the folder.
        there = set(s.client.search("ALL")) if many else set()
        _drop(name, validity, known - there)
        known &= there
    for uid in [u for u in list(odd) if u not in there]:
        odd.pop(uid, None)
    _marks_again(s, name, validity, known, was["changed"] if was and changed else 0)
    new = sorted(there - known - (odd.keys() - again), reverse=True)
    reading = new if most is None else new[:most]
    step = at_once(AT_ONCE)
    for start in range(0, len(reading), step):
        some = reading[start:start + step]
        read = read_headers(s, some)
        _store(name, validity, read, times)
        for u in some:
            if id_in(read.get(u) or {}) and b"FLAGS" in read[u]:
                odd.pop(u, None)
            else:
                tries = odd[u][1] if u in odd else 0
                odd[u] = time.time() + ODD_FOR[min(tries, len(ODD_FOR) - 1)], tries + 1
    whole = len(reading) == len(new)
    with transaction() as c:
        _still_kept(times)
        # Only what was true before anything was read, so nothing that happened meanwhile is passed over.
        c.execute("INSERT OR REPLACE INTO mail_folders (account, folder, validity, next, many, changed, whole) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (account, name, validity, following, many, changed, int(whole and not odd)))
    return whole


def _drop(folder: str, validity: int, uids: set[int]) -> None:
    if uids:
        with transaction() as c:
            c.executemany("DELETE FROM mail_places WHERE account = ? AND folder = ? AND validity = ? AND uid = ?",
                          [(gdrive.current(), folder, validity, u) for u in uids])


def _marks_again(s: Session, folder: str, validity: int, known: set[int], since: int) -> None:
    """Which of the emails known here are read and starred now."""
    if not known:
        return
    if since:
        answers = s.client.fetch("1:*", ["FLAGS"], [f"CHANGEDSINCE {since}"])
    else:
        marks_of(s, folder, validity, sorted(known)[-RECHECKED:])
        return
    now = {uid: _flags(a[b"FLAGS"]) for uid, a in answers.items() if uid in known and b"FLAGS" in a}
    set_marks(folder, validity, now)


def marks_of(s: Session, folder: str, validity: int, uids: list[int]) -> None:
    """Ask how these are marked now. The folder is open."""
    for start in range(0, len(uids), AT_ONCE):
        some = uids[start:start + AT_ONCE]
        answers = s.client.fetch(some, ["FLAGS"])
        set_marks(folder, validity, {u: _flags(answers[u][b"FLAGS"]) for u in some if b"FLAGS" in answers.get(u, {})})


def set_marks(folder: str, validity: int, now: dict[int, tuple[int, int, int, int]]) -> None:
    with connect() as c:
        had = {r["uid"]: (r["seen"], r["starred"], r["draft"], r["deleted"]) for r in c.execute(
            "SELECT uid, seen, starred, draft, deleted FROM mail_places WHERE account = ? AND folder = ? AND validity = ?",
            (gdrive.current(), folder, validity))} if now else {}
    if different := [(*flags, gdrive.current(), folder, validity, uid) for uid, flags in now.items() if had.get(uid, flags) != flags]:
        with transaction() as c:
            c.executemany("""UPDATE mail_places SET seen = ?, starred = ?, draft = ?, deleted = ?
                             WHERE account = ? AND folder = ? AND validity = ? AND uid = ?""", different)


# ---------- where emails are ----------


def places(ids: Iterable[str]) -> list[Place]:
    """Every copy of these emails, as far as is known. One another app has marked as deleted counts as gone."""
    with connect() as c:
        return [Place(r["n"], r["id"], r["folder"], r["validity"], r["uid"]) for r in c.execute(
            """SELECT n, id, folder, validity, uid FROM mail_places
               WHERE account = ? AND deleted = 0 AND id IN (SELECT value FROM json_each(?)) ORDER BY n""",
            (gdrive.current(), json.dumps(list(dict.fromkeys(ids)))))]


def by_folder(found: Iterable[Place]) -> Iterator[tuple[str, list[Place]]]:
    sorted_: dict[str, list[Place]] = {}
    for p in found:
        sorted_.setdefault(p.folder, []).append(p)
    yield from sorted_.items()


def surely(s: Session, folder: str, wanted: list[Place], change: bool) -> list[Place]:
    """Those of these emails that really are in the folder, which is left open: each is asked what it says, and has to be
    the very one that is meant. When the folder has been numbered again, they are looked for by what they say."""
    told = open_folder(s, folder, change)
    if any(p.validity != told[b"UIDVALIDITY"] for p in wanted):
        ids = {p.id for p in wanted}
        look(s, folder)
        wanted = [p for p in places(ids) if p.folder == folder]
        told = open_folder(s, folder, change)
    wanted = [p for p in wanted if p.validity == told[b"UIDVALIDITY"]]
    sure: list[Place] = []
    step = at_once(AT_ONCE)
    for start in range(0, len(wanted), step):
        some = wanted[start:start + step]
        answers = read_headers(s, [p.uid for p in some])
        others = set()
        for p in some:
            answer = answers.get(p.uid) or {}
            if not (its := id_in(answer)):
                continue
            if its != p.id:
                others.add(p.uid)
            elif b"\\deleted" in {f.lower() for f in answer.get(b"FLAGS", ())}:
                set_marks(folder, p.validity, {p.uid: _flags(answer[b"FLAGS"])})
            else:
                sure.append(p)
        if others:
            # Its number is another email's now, though the server never said it would number them again.
            _drop(folder, told[b"UIDVALIDITY"], others)
            with transaction() as c:
                c.execute("DELETE FROM mail_folders WHERE account = ? AND folder = ?", (gdrive.current(), folder))
    return sure


def best(copies: list[Place], known: dict[str, Folder]) -> Place:
    """The copy to read: one in the inbox, or anywhere but the trash and spam."""
    def rank(p: Place) -> int:
        kind = known[p.folder].kind if p.folder in known else None
        return 0 if kind == "INBOX" else 2 if kind in AWAY else 1

    return min(copies, key=rank)
