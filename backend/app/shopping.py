"""The shopping list: one list in Tasks, always there, that everything to buy goes on.

What someone types or says goes on it, and so do the ingredients of planned meals (modules/cooking). It is a list like any
other, so it can be shared. It holds each thing once: "onions" is already there when "3 onions" is, and
"an onion" makes it "4 onions"."""

import re
import threading

from . import tasks
from .aisles import AISLES
from .shopping_words import aisle_of, amounts, is_bare, is_name, thing, together

NAME = "Shopping"
# Every open task there is, rather than the first page of them.
ALL = 100_000
# Two amounts added at once would otherwise lose one.
_adding = threading.Lock()


# ---------- which list it is ----------


def mark(lists: list[dict]) -> list[dict]:
    """The lists with the shopping list marked as `shopping`, added as `unused` when there is none yet. Of several, one that is shared
    comes first, as it is the household's, then the one with most on it, then the one used last."""
    found = max((l for l in lists if is_name(l["name"])),
                key=lambda l: (bool(l["shared_by"] or l["shared_with"]), l["open"], l.get("latest") or ""), default=None)
    if found is None:
        found = {"name": NAME, "open": 0, "shared_with": [], "shared_by": None, "unused": True}
        lists = [*lists, found]
    found["shopping"] = True
    return lists


def the_list() -> dict:
    return next(l for l in tasks.lists() if l.get("shopping"))


def called(said: str) -> str:
    """The list meant by "the shopping list" or "groceries". Another by that very name is meant while something is on it,
    unless there is one shared at home."""
    lists = tasks.lists()
    ours = next(l for l in lists if l.get("shopping"))
    name = re.sub(r"\s+list$", "", said.strip(), flags=re.IGNORECASE).lower()
    if ours["shared_by"] or ours["shared_with"]:
        return ours["name"]
    return next((l["name"] for l in lists if l["name"].lower() == name and l["open"]), ours["name"])


def placed(name: str) -> str:
    """Where a task for the list `name` goes: on that list if there is one, else on the shopping list. The first thing to go
    on it names it."""
    lists = tasks.lists()
    name = re.sub(r"^shopping list$", NAME, name.strip(), flags=re.IGNORECASE)
    ours = next(l for l in lists if l.get("shopping"))
    if exact := next((l["name"] for l in lists if l["name"].lower() == name.lower()), None):
        return exact
    return name if ours.get("unused") else ours["name"]


# ---------- in the order of a shop ----------


def with_aisles(found: list[dict]) -> list[dict]:
    """Tasks, those on a shopping list with the `aisle` each is in: its name, its place among them, and what the line is for,
    so the same things come together."""
    for t in found:
        if is_name(t["list"]):
            name = aisle_of(t["text"])
            t["aisle"] = {"at": AISLES.index(name), "name": name, "thing": thing(t["text"])}
    return found


# ---------- each thing once ----------


def already(text: str, list_name: str) -> dict | None:
    """The line for this on the list, or None when it has to be added. An amount is added to what is there: "an onion" makes
    3 onions 4. Without one there is nothing to add, so the line stays as it is, and is marked `already`.

    What the person asked for is kept in `asked_for`, so it stays when what the meals need changes (modules/cooking)."""
    what = thing(text)
    with _adding:
        there = [t for t in tasks.list_tasks(list_name=list_name, limit=ALL) if not t["parent_id"] and thing(t["text"]) == what]
        said = amounts(text)
        if said:
            # One for a certain day is apart from the rest.
            there = sorted((t for t in there if not t["due"]), key=lambda t: is_bare(t["text"]))
        if not there:
            return None
        line = there[0]
        if not said or (is_bare(line["text"]) and all(n.quantity <= 1 and not n.unit for n in said)):
            return {**tasks.update(line["id"], {"asked_for": line["asked_for"] or (line["text"] if said else text)}), "already": True}
        asked = together(line["asked_for"], text) if line["asked_for"] else text
        return {**tasks.update(line["id"], {"text": together(line["text"], text), "asked_for": asked}), "added_to": True}
