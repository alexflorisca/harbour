"""What the planned meals need, put on the shopping list (app/shopping.py) beside whatever else is on it.

Harbour remembers which lines it wrote (`meal_shopping`). Making the list again changes only those, and only while nobody
has touched them: what someone added, reworded, dated, ticked or deleted stays as they left it. The one exception is
something they asked for that the meals need too: it is one line, for both. Their own "2 onions" becomes "5 onions" when
the meals need 3, and goes back to 2 if they no longer do. `asked_for` on the task is their part, `meal_shopping` the meals'. Once made for some days, the list follows the plan for them (`follow`).
"""

import json
import logging
import threading
from dataclasses import dataclass, replace
from datetime import date, timedelta

from bs4 import BeautifulSoup

from app import measures, shared_lists, shopping, tasks
from app.dates import written_date
from app.db import connect, kv_get, kv_set, now
from app.shopping_words import is_bare, restated, same, thing, together

from . import mealplan

CUPBOARD = "Check the cupboard"
# The days the list has been made for, which it follows: [first, the day after the last] of each.
FOLLOWED = "shopping_days"
# The units the lines were last written in. Unset for a list from before there was a choice.
WRITTEN_IN = "shopping_units"
# Set once what a list had among the things to buy, from before it counted as in the cupboard, has been moved there.
CUPBOARD_FILLED = "shopping_cupboard_filled"
_lock = threading.Lock()
log = logging.getLogger(__name__)


@dataclass
class Line:
    """A line Harbour wrote, for the meals from `start` up to but not including `until`."""
    task_id: str
    #: Whose list it is on: see `_place`.
    place: str
    #: The ingredient, or "" for the task the cupboard's lines are under.
    key: str
    text: str
    start: str
    until: str


def _place(name: str) -> str:
    """Which list this is, however the person sees its name: that changes when they start or finish one of their own."""
    shared = shared_lists.named(name)
    return f"{shared.host.id}:{shared.name.lower()}" if shared else f":{name.lower()}"


def _needed(start: str, end: str) -> dict[str, tuple[str, bool]]:
    """What the meals on these days need, alphabetically: each line and whether it is usually in the cupboard."""
    found: dict[str, tuple[str, bool]] = {}
    for label, in_cupboard in mealplan.shopping_lines(start, (date.fromisoformat(end) - date.fromisoformat(start)).days):
        label = label[:400]
        key = thing(label)
        found[key if key not in found else label.lower()] = (label, in_cupboard)
    return found


def _written() -> list[Line]:
    with connect() as c:
        return [Line(**dict(r)) for r in c.execute("SELECT task_id, place, key, text, start, until FROM meal_shopping")]


def _remember(line: Line) -> None:
    with connect() as c:
        c.execute('INSERT OR REPLACE INTO meal_shopping (task_id, place, key, text, start, until) VALUES (?, ?, ?, ?, ?, ?)',
                  (line.task_id, line.place, line.key, line.text, line.start, line.until))


def _forget(line: Line) -> None:
    with connect() as c:
        c.execute("DELETE FROM meal_shopping WHERE task_id = ?", (line.task_id,))


def _untouched(line: Line, task: dict) -> bool:
    """Still as Harbour wrote it and where it put it, with whatever was asked for on top, so Harbour may change it."""
    return not task["done"] and _place(task["list"] or "") == line.place and same(_with_asked(line.text, task), task["text"]) and _undated(task)


def _undated(task: dict) -> bool:
    return not (task["due"] or task["priority"] or task["repeat"])


def _with_asked(label: str, task: dict) -> str:
    return together(label, task["asked_for"]) if task["asked_for"] else label


def make(start: str, days: int = 7) -> dict:
    """Put what these days' meals need on the shopping list. Returns the list's name, how many lines were added, and
    `note`, the shopping list Harbour used to write when lines someone added to it were left there."""
    if days < 1:
        raise ValueError("a shopping list is for at least a day")
    end = (date.fromisoformat(start) + timedelta(days=days)).isoformat()
    with _lock:  # A double tap would otherwise add everything twice.
        return _make(start, end)


def follow(*days: str) -> None:
    """The plan has changed on these days. If the list was made for them, bring it in step. The change to the plan is made
    by now, so nothing that goes wrong here may undo it."""
    try:
        with _lock:
            today = date.today().isoformat()
            for start, end in _followed():
                if any(start <= day < end for day in days):
                    _make(max(start, today), end)
    except Exception:
        log.exception("couldn't bring the shopping list in step with the meal plan")


def change_units() -> None:
    """Say the lines Harbour wrote again in the units chosen now. What someone wrote or reworded stays as they put it."""
    wanted = measures.units()
    if kv_get(WRITTEN_IN) == wanted:
        return
    with _lock:
        everything = {t["id"]: t for t in tasks.list_tasks(limit=shopping.ALL)}
        for line in _written():
            if not line.key:
                continue
            text, task = restated(line.text), everything.get(line.task_id)
            if text == line.text:
                continue
            if task and _untouched(line, task):
                tasks.update(task["id"], {"text": _with_asked(text, task)})
            _remember(replace(line, text=text, key=thing(text)))
        kv_set(WRITTEN_IN, wanted)


def fill_cupboard() -> None:
    """Once: put the oils, ghee and spices Harbour wrote among what to buy under "Check the cupboard", as new ones are."""
    if kv_get(CUPBOARD_FILLED):
        return
    with _lock:
        written, everything = _written(), {t["id"]: t for t in tasks.list_tasks(limit=shopping.ALL)}
        cupboards = {line.place: line for line in written if not line.key and line.task_id in everything}
        for line in written:
            # Hing and asafoetida weren't the same thing before.
            if line.key and line.key != thing(line.text):
                _remember(replace(line, key=thing(line.text)))
            task = everything.get(line.task_id)
            # What someone asked for as well is to be bought.
            if not line.key or not task or task["parent_id"] or task["asked_for"] or not _untouched(line, task):
                continue
            if mealplan.staple(mealplan.bare_name(line.text), line.text):
                if line.place not in cupboards:
                    cupboards[line.place] = _new_cupboard(task["list"], line.place, line.start, line.until)
                tasks.update(task["id"], {"parent_id": cupboards[line.place].task_id})
        kv_set(CUPBOARD_FILLED, "1")


def _new_cupboard(name: str, place: str, start: str, end: str, ts: str | None = None) -> Line:
    parent = tasks.add(CUPBOARD, list_name=name, created_at=ts, even_if_there=True)
    line = Line(parent["id"], place, "", CUPBOARD, start, end)
    _remember(line)
    return line


def _followed() -> list[list[str]]:
    return [days for days in json.loads(kv_get(FOLLOWED) or "[]") if days[1] > date.today().isoformat()]


def _make(start: str, end: str) -> dict:
    # Days made for again, or partly, are one stretch with these.
    apart = [d for d in _followed() if d[1] <= start or d[0] >= end]
    over = [d for d in _followed() if d not in apart]
    kv_set(FOLLOWED, json.dumps(sorted([*apart, [min([start, *(d[0] for d in over)]), max([end, *(d[1] for d in over)])]])))
    target = shopping.the_list()
    name, place = target["name"], _place(target["name"])
    needed = _needed(start, end)
    note = _bring_over_the_note(name, place, needed, start, end, shared=bool(target["shared_by"] or target["shared_with"]))

    everything = {t["id"]: t for done in (True, False) for t in tasks.list_tasks(done=done, limit=shopping.ALL)}
    written = _written()
    covered: set[str] = set()

    ours, parents = [], []
    today = date.today().isoformat()
    for line in written:
        task = everything.get(line.task_id)
        if not line.key:
            parents.append((line, task))
            continue
        here, over = line.place == place, line.until <= today
        overlaps = line.start < end and start < line.until
        if here and not over and not overlaps:
            continue  # Another week's, still to be shopped for.
        if task and _untouched(line, task) and not _under(task, everything):
            ours.append((line, task, here and not over))
        elif over or not (here or (task and task["done"])):
            _forget(line)
        elif line.key in needed and overlaps:
            # Bought, deleted or reworded. It still does for the same amount, also once some of its meals are eaten.
            for_all = _needed(line.start, end) if line.start < start else needed
            if any(same(line.text, label) for label in (needed[line.key][0], for_all.get(line.key, ("",))[0])):
                covered.add(line.key)

    # Asked for already: one line does for both, with the amounts added up. One with a day of its own is left as it is, and
    # what is only to be looked for in the cupboard needs no amount.
    ids = {line.task_id for line in _written()}
    for task in list(everything.values()):
        key = thing(task["text"])
        if task["done"] or task["id"] in ids or key not in needed or key in covered or (task["list"] or "").lower() != name.lower():
            continue
        label, in_cupboard = needed[key]
        if not (in_cupboard or is_bare(label) or task["parent_id"]) and _undated(task):
            covered.add(key)
            tasks.update(task["id"], {"text": together(label, task["text"]), "asked_for": task["text"]})
            _remember(Line(task["id"], place, key, label, start, end))
        elif task["text"].lower() == label.lower() or not task["parent_id"] and (in_cupboard or is_bare(label) or is_bare(task["text"])):
            covered.add(key)

    cupboard = next((line for line, task in parents if task and not task["done"] and line.place == place), None)
    for line, task, current in ours:
        wanted = needed.get(line.key)
        if current and wanted and line.key not in covered and wanted[1] == bool(task["parent_id"]):
            if line.text != wanted[0]:
                tasks.update(task["id"], {"text": _with_asked(wanted[0], task)})
            _remember(Line(line.task_id, place, line.key, wanted[0], start, end))
            covered.add(line.key)
        else:
            if task["asked_for"]:
                # Someone wants it whatever the meals need.
                tasks.update(task["id"], {"text": task["asked_for"], "asked_for": None})
            else:
                tasks.delete(task["id"])
                everything.pop(task["id"])
            _forget(line)

    missing = {key: line for key, line in needed.items() if key not in covered}
    # Lists show the newest first, and in the order they were added when that was at the same time.
    ts = now()
    for in_cupboard in (False, True):
        for key, (label, kept) in missing.items():
            if kept != in_cupboard:
                continue
            if in_cupboard and not cupboard:
                cupboard = _new_cupboard(name, place, start, end, ts)
            under = cupboard.task_id if in_cupboard else None
            made = tasks.add(label, list_name=name, parent_id=under, created_at=ts, even_if_there=True)
            everything[made["id"]] = made
            _remember(Line(made["id"], place, key, label, start, end))

    for line, task in parents:
        if not task or task["done"]:
            _forget(line)
        elif not _under(task, everything) and _untouched(line, task):
            tasks.delete(task["id"])
            _forget(line)
    return {"list": name, "added": len(missing), "note": note}


def _under(task: dict, everything: dict[str, dict]) -> bool:
    return any(t["parent_id"] == task["id"] for t in everything.values())


def _bring_over_the_note(name: str, place: str, needed: dict[str, tuple[str, bool]], start: str, end: str,
                         shared: bool) -> str | None:
    """Once: the list was a note before. What was ticked there for this week stays bought, and what the person added
    themselves comes along, unless others would then see it: the note's id is returned instead. The note is kept."""
    note_id, written = kv_get("shopping_list_note"), kv_get("shopping_list_lines")
    if not note_id:
        return None
    with connect() as c:
        note = c.execute("SELECT title, body_html FROM items WHERE id = ? AND trashed_at IS NULL", (note_id,)).fetchone()
    left = None
    if note:
        lines = [(li.get_text(" ", strip=True), li.get("data-checked") == "true")
                 for li in BeautifulSoup(note["body_html"] or "", "html.parser").find_all("li") if not li.find_parent("li")]
        last = date.fromisoformat(end) - timedelta(days=1)
        if note["title"].endswith(written_date(last, '%-d %b')):
            bought = {text for text, ticked in lines if ticked}
            for key, (label, _) in needed.items():
                if label in bought:
                    _remember(Line(f"note:{key}", place, key, label, start, end))
        # Which lines are the person's isn't known of a list written before Harbour kept its own.
        own = [text for text, ticked in lines if text and not ticked and text not in json.loads(written)] if written else []
        if own and shared:
            left = note_id
        elif own:
            there = {t["text"].lower() for t in tasks.list_tasks(list_name=name, limit=shopping.ALL)}
            for text in own:
                if text.lower() not in there:
                    tasks.add(text, list_name=name)
    kv_set("shopping_list_note", None)
    kv_set("shopping_list_lines", None)
    return left
