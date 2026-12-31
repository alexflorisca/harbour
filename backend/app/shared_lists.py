"""Task lists shared between people on this server, such as one shopping list for a household.

A shared list stays in the library of the person who shared it, and the people it is shared with read and change its
tasks there. So there is one copy, nothing to keep in step, and nobody reaches anything else in that library: every way
in is by a list that was shared with them. Who shares what is kept with the accounts (`accounts.shared_lists`).
"""

import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from . import accounts, tenant
from .db import connect

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Shared:
    """A list someone else shared with the current person."""
    host: tenant.User
    #: Its name in the library it is in.
    name: str
    #: What the current person sees it as: its name, or "Shopping · Sam" beside a Shopping list of their own.
    label: str

    def seen(self, row: dict) -> dict:
        """A task as the current person sees it. The note or email a task came from is private, so it is left out,
        and so is who it is waiting on."""
        hidden = {k: None for k in ("item_id", "item_title", "item_source", "link", "link_title", "waiting", "asks") if k in row}
        return {**row, **hidden, "list": self.label, "shared_by": _called(self.host.name, self.host.email)}


def _called(name: str, email: str) -> str:
    return name or email


def _person() -> tenant.User | None:
    """Whoever is asking, when there are other people to share with."""
    return tenant.current() if accounts.enabled() else None


def with_me() -> list[Shared]:
    """The lists shared with the current person, oldest first."""
    me = _person()
    rows = accounts.lists_shared_with(me.email) if me else []
    if not rows:
        return []
    # A list of their own keeps its name while it is in use. A finished one gives way to the shared one.
    with connect() as c:
        taken = {r["list"].lower() for r in c.execute("SELECT DISTINCT list FROM tasks WHERE done = 0 AND list IS NOT NULL")}
    taken |= {name.lower() for name in accounts.lists_shared_by(me.id)}
    found = []
    for host, name in rows:
        first = host.name.split(" ")[0] or host.email
        names = (name, f"{name} · {first}", f"{name} · {host.email}")
        label = next((n for n in names if n.lower() not in taken), names[-1])
        taken.add(label.lower())
        found.append(Shared(host, name, label))
    return found


def named(label: str | None) -> Shared | None:
    """The list shared with the current person that they see by this name, unless it is one of their own."""
    label = (label or "").strip().lower()
    return next((s for s in with_me() if s.label.lower() == label), None) if label else None


def holding(task_id: str) -> Shared | None:
    """The shared list a task is on, or None when it is the person's own, or nothing they may see."""
    if not _person():
        return None
    with connect() as c:
        if c.execute("SELECT 1 FROM tasks WHERE id = ?", (task_id,)).fetchone():
            return None
    for s in with_me():
        with tenant.use(s.host), connect() as c:
            if c.execute("SELECT 1 FROM tasks WHERE id = ? AND list = ? COLLATE NOCASE", (task_id, s.name)).fetchone():
                return s
    return None


def gather(read: Callable[[str | None], list[dict]], label: str | None = None) -> list[dict]:
    """What `read` finds in the person's own tasks and in every list shared with them, or only in the list called
    `label`. `read` is given the list to keep to, None for all of them, and runs on the library it is reading. Whatever
    it reads must keep to that list: it is all that is shared."""
    found = read(label)
    for s in with_me():
        if label and s.label.lower() != label.strip().lower():
            continue
        try:
            with tenant.use(s.host):
                rows = read(s.name)
        except sqlite3.Error:
            # Someone else's library that can't be read mustn't take this person's own tasks with it.
            log.exception("couldn't read a list shared by %s", s.host.id)
            continue
        found += [s.seen(r) for r in rows]
    return found


# ---------- sharing ----------


def _sharing() -> tenant.User:
    me = _person()
    if not me or not accounts.get_user(me.id):
        raise ValueError("Sharing needs everyone to sign in with their own account.")
    return me


def people(name: str) -> list[dict]:
    """Who the person can share a list with, and whether it is. The owner invited everyone, so sees them all; anyone else
    sees the owner and those they already share with, and can give the address of others."""
    me = _sharing()
    everyone = accounts.people()
    chosen = set(accounts.lists_shared_by(me.id).get(name.strip().lower(), []))
    known = {e for emails in accounts.lists_shared_by(me.id).values() for e in emails}
    known |= {host.email for host, _ in accounts.lists_shared_with(me.email)} | {accounts.owner().email}
    joined = [{"email": u["email"], "name": u["name"], "picture": u["picture"], "joined": True} for u in everyone["users"]
              if u["id"] != me.id and (me.owner or u["email"] in known)]
    invited = [{"email": i["email"], "name": "", "picture": None, "joined": False} for i in everyone["invites"]
               if me.owner or i["email"] in chosen]
    return [{**p, "shared": p["email"] in chosen} for p in joined + invited]


def share(name: str, email: str) -> None:
    """Share one of the person's own lists. The owner can share with someone who hasn't joined, which invites them."""
    me = _sharing()
    name, email = name.strip()[:60], email.strip().lower()
    if not name:
        raise ValueError("Choose a list to share.")
    if named(name):
        raise ValueError("This list belongs to someone else, so only they can share it.")
    if email == me.email:
        raise ValueError("That’s your own address.")
    if not accounts.may_sign_in(email):
        if not me.owner:
            raise ValueError("Nobody with that address uses this Harbour. Whoever runs it can invite them.")
        accounts.invite(email)
    accounts.share_list(me.id, name, email)


def unshare(name: str, email: str) -> None:
    accounts.unshare_list(_sharing().id, name.strip(), email.strip().lower())


def leave(label: str) -> None:
    """Stop seeing a list someone shared. Its tasks stay with them."""
    if s := named(label):
        accounts.unshare_list(s.host.id, s.name, _sharing().email)


def shared_by_me() -> dict[str, list[str]]:
    """The names of the people each of the person's own lists is shared with, by the list's name in lower case."""
    me = _person()
    mine = accounts.lists_shared_by(me.id) if me else {}
    if not mine:
        return {}
    names = {u["email"]: u["name"] for u in accounts.people()["users"]}
    return {name: [_called(names.get(e, ""), e) for e in emails] for name, emails in mine.items()}
