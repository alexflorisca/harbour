"""What the person said doesn't belong together: this note isn't about that task, that Sam isn't the one this event means.

Harbour works out what goes with what each time it is asked (related.py, task_needs.py), so a match someone takes away
has to be remembered, or it would be back. Each is a pair of keys, and holds from both sides: a task that isn't about
Sam doesn't show with Sam either.

A key is a kind and an id: "task:…", "item:…", "event:…", "person:…" (a contact's id), "mail:…" (a Gmail conversation),
"file:<conversation>/<name>" (what came with an email) and "org:<name>"."""

import re
from collections.abc import Collection, Iterable

from . import contacts
from .db import connect, now, transaction

KEY = r"^(task|item|event|person|mail|file|org):\S.{0,500}$"
# Google names each time of a repeating event after its series: "abc_20270101T090000Z".
_ONE_TIME = re.compile(r"_(?:R)?\d{8}(?:T\d{6}Z?)?$")


def together(name: str) -> str:
    """A name as it's compared: "British Gas" and "britishgas" are one."""
    return re.sub(r"[\W_]+", "", name.casefold())


def event(event_id: str) -> str:
    """What is wrong for one time of a repeating event is wrong for all of them."""
    return f"event:{_ONE_TIME.sub('', event_id)}"


def org(name: str) -> str:
    return f"org:{together(name)}"


def person(p: dict) -> list[str]:
    """Someone's keys: their addresses, which stay the same when their contact is saved again or joined with another."""
    return [f"person:{a}" for a in p["emails"]] or [f"person:{i}" for i in p.get("ids") or [p["id"]]]


def kept_as(key: str) -> list[str]:
    """The keys something goes by here."""
    kind, _, id_ = key.partition(":")
    if kind == "event":
        return [event(id_)]
    if kind == "org":
        return [org(id_)]
    if kind == "person" and (p := contacts.by_id().get(id_) or contacts.person(id_)):
        return person(p)
    return [key]


def _pairs(a: str, b: str) -> list[tuple[str, str]]:
    return [tuple(sorted((x, y))) for x in kept_as(a) for y in kept_as(b)]


def say(a: str, b: str) -> None:
    with transaction() as c:
        c.executemany("INSERT OR IGNORE INTO unrelated (a, b, at) VALUES (?, ?, ?)", [(*p, now()) for p in _pairs(a, b)])


def take_back(a: str, b: str) -> None:
    with transaction() as c:
        c.executemany("DELETE FROM unrelated WHERE a = ? AND b = ?", _pairs(a, b))


def to(keys: str | Iterable[str]) -> frozenset[str]:
    """Everything said not to belong with any of these keys, as they are kept."""
    keys = [keys] if isinstance(keys, str) else [*keys]
    with connect() as c:
        return frozenset(r[0] for k in keys for r in c.execute(
            "SELECT b FROM unrelated WHERE a = ? UNION ALL SELECT a FROM unrelated WHERE b = ?", (k, k)))


def is_person(p: dict, among: Collection[str]) -> bool:
    return bool(among) and any(k in among for k in person(p))


def ids(kind: str, among: Collection[str]) -> set[str]:
    """The ids of one kind among some keys."""
    return {k.removeprefix(f"{kind}:") for k in among if k.startswith(f"{kind}:")}
