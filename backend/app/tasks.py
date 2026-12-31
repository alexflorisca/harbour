"""To-dos. Those added in words ("call the plumber tomorrow #home") are read in quickadd.py.

A task on a list someone shared is in their library (shared_lists.py). The functions here reach it there, so nothing that
uses them needs to know whose it is."""

import re
import sqlite3
from collections.abc import Callable
from datetime import date, time
from functools import wraps
from typing import Any, Concatenate

from . import accounts, renames, shared_lists, shopping_words, task_watch, tenant
from .db import connect, new_id, now, transaction
from .items import NotFound
from .ordering import by_name
from .quickadd import next_at, next_due, parse

# How often a task comes round: "wd" is Monday to Friday, otherwise a count and d, w, m or y ("2w" is fortnightly).
REPEAT_RE = re.compile(r"^(wd|[1-9]\d{0,2}[dwmy])$")

SELECT = f"""SELECT t.id, t.text, t.due, t.time, t.repeat, t.repeat_day, t.list, t.done, t.done_at, t.item_id, t.created_at, t.updated_at,
                   t.priority, t.parent_id, t.link, t.link_title, t.put_off, t.asked_for,
                   i.title AS item_title, i.source AS item_source, {task_watch.COLUMNS}
            FROM tasks t LEFT JOIN items i ON i.id = t.item_id AND i.trashed_at IS NULL {task_watch.JOIN}"""


def _wherever_it_is[**P, R](fn: Callable[Concatenate[str, P], R]) -> Callable[Concatenate[str, P], R]:
    """Runs `fn` on the library that has the task: the person's own, or that of whoever shared its list."""

    @wraps(fn)
    def run(task_id: str, *args: P.args, **kwargs: P.kwargs) -> R:
        shared = shared_lists.holding(task_id)
        if not shared:
            return fn(task_id, *args, **kwargs)
        with tenant.use(shared.host):
            answer = fn(task_id, *args, **kwargs)
        return shared.seen(answer) if isinstance(answer, dict) else answer

    return run


def _row(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["done"] = bool(d["done"])
    return task_watch.shown(d)


def _valid_due(value: str | None) -> str | None:
    if not value:
        return None
    try:
        due = date.fromisoformat(value)
    except ValueError:
        raise ValueError("due dates are YYYY-MM-DD") from None
    # Far-off years would overflow the date sums for repeats and the calendar feed.
    if not 1900 <= due.year <= 2200:
        raise ValueError("due dates must be between 1900 and 2200")
    return due.isoformat()


def _valid_time(value: str | None) -> str | None:
    if not value:
        return None
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError("times are HH:MM, like 15:00")
    return value


def _list_name(c: sqlite3.Connection, name: str | None) -> str | None:
    """Lists match case-insensitively, keeping the spelling first used."""
    name = (name or "").strip()[:60]
    if not name:
        return None
    row = c.execute("SELECT list FROM tasks WHERE list = ? COLLATE NOCASE LIMIT 1", (name,)).fetchone()
    return row["list"] if row else name


def list_tasks(done: bool = False, list_name: str | None = None, limit: int = 500) -> list[dict]:
    """Open tasks, dated ones soonest first (those with a time before the rest of their day) and then undated ones newest
    first; or done ones, most recent first. With those on lists shared with the person. Ones that are `waiting` are
    among them: `task_watch.in_sight` leaves those out, for what is to be done now."""
    order = "t.done_at DESC" if done else "t.due IS NULL, t.due, t.time IS NULL, t.time, t.priority = 0, t.priority, t.created_at DESC"

    def read(only: str | None) -> list[dict]:
        where, params = ["t.done = ?"], [int(done)]
        if only:
            where.append("t.list = ? COLLATE NOCASE")
            params.append(only)
        with connect() as c:
            return [_row(r) for r in c.execute(f"{SELECT} WHERE {' AND '.join(where)} ORDER BY {order} LIMIT ?", (*params, limit))]

    found = shared_lists.gather(read, list_name)
    # In the same order again, now that they come from more than one library.
    if done:
        found.sort(key=lambda t: t["done_at"] or "", reverse=True)
    else:
        found.sort(key=lambda t: t["created_at"], reverse=True)
        found.sort(key=lambda t: (t["due"] is None, t["due"] or "", t["time"] is None, t["time"] or "", t["priority"] == 0, t["priority"]))
    return found[:limit]


def lists() -> list[dict]:
    """Every list by name, with how many open tasks it has. `shared_with` names the people one of the person's own is
    shared with, and `shared_by` whoever shared one with them. The shopping list is always among them, as `shopping`."""
    from . import shopping

    def read(only: str | None) -> list[dict]:
        where, params = ("list = ? COLLATE NOCASE", (only,)) if only else ("list IS NOT NULL", ())
        with connect() as c:
            return [dict(r) for r in c.execute(f"SELECT list AS name, SUM(done = 0) AS open, MAX(created_at) AS latest FROM tasks WHERE {where} "
                                               "GROUP BY list COLLATE NOCASE", params)]

    own = {r["name"].lower(): {**r, "shared_with": [], "shared_by": None} for r in read(None)}
    if mine := shared_lists.shared_by_me():
        # A shared list is there even with nothing on it.
        for name in accounts.shared_list_names(tenant.current().id):
            own.setdefault(name.lower(), {"name": name, "open": 0, "shared_by": None})["shared_with"] = mine[name.lower()]
    for s in shared_lists.with_me():
        with tenant.use(s.host):
            count = sum(r["open"] for r in read(s.name))
        own[s.label.lower()] = {"name": s.label, "open": count, "shared_with": [], "shared_by": s.host.name or s.host.email}
    found = [{k: v for k, v in r.items() if k != "latest"} for r in shopping.mark(list(own.values()))]
    return sorted(found, key=lambda r: by_name(r["name"]))


@_wherever_it_is
def get(task_id: str) -> dict:
    with connect() as c:
        row = c.execute(f"{SELECT} WHERE t.id = ?", (task_id,)).fetchone()
    if not row:
        raise NotFound(task_id)
    return _row(row)


def _valid_repeat(value: str | None) -> str | None:
    if not value:
        return None
    if not REPEAT_RE.fullmatch(value):
        raise ValueError('repeats are "wd" (weekdays) or a count and d, w, m or y, like "1w" or "2m"')
    return value


def _valid_priority(value: int | None) -> int:
    if value is None:
        return 0
    if value not in (0, 1, 2, 3):
        raise ValueError("priority is 1 (highest) to 3, or 0 for none")
    return value


# More than this of what is typed for one task isn't read, as only 500 characters are kept.
LONGEST_TYPED = 2000


def _valid_text(value: str) -> str:
    text = value.strip()[:500]
    if not text:
        raise ValueError("a task needs some text")
    return text


def _valid_link(value: str | None) -> str | None:
    """Only a web address: it is opened with a tap."""
    if not value:
        return None
    if not re.fullmatch(r"https://\S{1,2000}", value):
        raise ValueError("a task links to an https address")
    return value


def _valid_parent(c: sqlite3.Connection, task_id: str, parent_id: str | None) -> str | None:
    if not parent_id:
        return None
    if parent_id == task_id or not c.execute(
            "SELECT 1 FROM tasks WHERE id = ? AND parent_id IS NULL", (parent_id,)).fetchone():
        raise ValueError("a subtask goes under a task that isn't itself a subtask")
    if c.execute("SELECT 1 FROM tasks WHERE parent_id = ?", (task_id,)).fetchone():
        raise ValueError("a task with subtasks can't become a subtask")
    return parent_id


def add(text: str, due: str | None = None, list_name: str | None = None, item_id: str | None = None,
        quick: bool = False, repeat: str | None = None, priority: int | None = None, parent_id: str | None = None,
        task_id: str | None = None, time: str | None = None, link: str | None = None, link_title: str | None = None,
        created_at: str | None = None, even_if_there: bool = False) -> dict:
    """Add a task. With `quick`, a date phrase, a time ("at 3pm"), a repeat ("every friday"), a priority ("!1") and #list
    in the text are picked out (explicit values win). A repeating task with no date starts today, and one with only a time is for the
    next time the clock says it. A subtask goes on its parent's list. A `task_id` that is already there is the same task
    sent again. `item_id` is the item it was made from, or `link` and `link_title` anything else, such as an email.
    Tasks given the same `created_at` stay in the order they are added. The shopping list holds each thing once, so for one
    that is there the answer is that task, marked `already`, or `added_to` when an amount went on it, unless `even_if_there`."""
    from . import shopping

    if quick:
        from . import mentions

        blank, back = mentions.blanked(text[:LONGEST_TYPED])
        parsed = parse(blank, known_lists=[l["name"] for l in lists()])
        text, due, list_name = back(parsed["text"]), due or parsed["due"], list_name or parsed["list"]
        repeat = repeat or parsed["repeat"]
        priority = priority or parsed["priority"]
        time = time or parsed["time"]
        if shopping_words.is_name(list_name) and not (parent_id or due or item_id or link):
            *others, text = shopping_words.things(text, spoken=False) or [text]
            for other in others:
                add(other, None, list_name, priority=priority)
    if shopping_words.is_name(list_name) and not parent_id:
        list_name = shopping.placed(list_name)
        if not (even_if_there or due or time or repeat or item_id or link) and (there := shopping.already(_valid_text(text), list_name)):
            return there
    shared = shared_lists.holding(parent_id) if parent_id else shared_lists.named(list_name)
    if shared:
        if item_id or link:
            raise ValueError("a task on a list someone shared with you can't link to your note or email")
        with tenant.use(shared.host):
            made = add(text, due, shared.name, time=time, repeat=repeat, priority=priority, parent_id=parent_id, task_id=task_id,
                       created_at=created_at, even_if_there=True)
        if (made["list"] or "").lower() != shared.name.lower():
            raise NotFound(task_id)  # The id is one of their other tasks.
        return shared.seen(made)
    priority = _valid_priority(priority)
    text = _valid_text(text)
    repeat = _valid_repeat(repeat)
    time = _valid_time(time)
    link = _valid_link(link)
    due = _valid_due(due) or (date.today().isoformat() if repeat else _day_for(time))
    task_id, ts = task_id or new_id(), created_at or now()
    with transaction() as c:
        if c.execute("SELECT 1 FROM tasks WHERE id = ?", (task_id,)).fetchone():
            return get(task_id)
        if item_id and not c.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
            raise NotFound(item_id)
        if parent_id:
            parent = c.execute("SELECT list, parent_id FROM tasks WHERE id = ?", (parent_id,)).fetchone()
            if not parent:
                raise NotFound(parent_id)
            if parent["parent_id"]:
                raise ValueError("subtasks can't have subtasks of their own")
            list_name = parent["list"]
        c.execute(
            "INSERT INTO tasks (id, text, due, time, repeat, repeat_day, list, item_id, priority, parent_id, link, link_title, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (task_id, text, due, time, repeat, date.fromisoformat(due).day if repeat else None, _list_name(c, list_name),
             item_id, priority, parent_id, link, (link_title or "").strip()[:200] or None if link else None, ts, ts),
        )
        renames.in_task(c, task_id, text)
    return get(task_id)


def _day_for(at: str | None) -> str | None:
    return next_at(time.fromisoformat(at)).isoformat() if at else None


def update(task_id: str, changes: dict) -> dict:
    """Change a task. Ticking off a repeating task logs a done copy and moves the task to its next date. `due_was` among
    the changes is the date it had where it was ticked: if it has moved on since, someone else ticked it first. `put_off`
    is the day it was first for, given when it is moved on with others rather than given a day of its own. `kept` says
    the person still wants it as it is, which counts as touching it. `waiting_until` sets it aside until that day or a
    reply, and None brings it back."""
    shared = shared_lists.holding(task_id)
    if "list" in changes:
        # Moving a task between libraries would show it to people, or take it from them, as a side effect.
        if (shared and (changes["list"] or "").strip().lower() != shared.label.lower()) or (
                not shared and shared_lists.named(changes["list"])):
            raise ValueError("a task can't be moved to or from a list someone shared with you: add it there instead")
        if shared:
            changes = {k: v for k, v in changes.items() if k != "list"}
    if "waiting_until" in changes and shared:
        raise ValueError("only whoever shared this list can set its tasks aside")
    if not shared:
        return _update(task_id, changes)
    if changes.get("parent_id") and shared_lists.holding(changes["parent_id"]) != shared:
        raise ValueError("a subtask goes under a task on the same list")
    with tenant.use(shared.host):
        changed = _update(task_id, changes)
    return shared.seen(changed)


def _update(task_id: str, changes: dict) -> dict:
    values: dict[str, Any] = {}
    changes = dict(changes)
    due_was = changes.pop("due_was", None)
    kept = changes.pop("kept", None)
    if "waiting_until" in changes:
        until = _valid_due(changes.pop("waiting_until"))
        task_watch.set_waiting(get(task_id), until)
    with transaction() as c:
        current = c.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not current:
            raise NotFound(task_id)
        if "repeat" in changes:
            values["repeat"] = _valid_repeat(changes["repeat"])
        repeat = values["repeat"] if "repeat" in values else current["repeat"]
        if changes.get("done") and (current["done"] or (repeat and due_was and current["due"] != due_was)):
            del changes["done"]
        moving_on = bool(changes.get("done") and repeat)
        if moving_on:
            _log_done(c, task_id)
            c.execute("DELETE FROM task_watch WHERE task_id = ?", (task_id,))
            due = changes.get("due") or current["due"] or date.today().isoformat()
            changes = {**changes, "due": _next_from_today(date.fromisoformat(due), repeat, current["repeat_day"]).isoformat()}
            del changes["done"]
        if changes.get("text") is not None:
            values["text"] = _valid_text(changes["text"])
        if "asked_for" in changes:
            values["asked_for"] = changes["asked_for"]
        if "due" in changes:
            values["due"] = _valid_due(changes["due"])
        if "time" in changes:
            values["time"] = _valid_time(changes["time"])
            if values["time"] and not (values["due"] if "due" in values else current["due"]):
                values["due"] = _day_for(values["time"])
        if repeat and "repeat" in changes and not changes.get("due") and not current["due"]:
            # A repeating task needs a date to repeat from; adding one on its own starts it today, as add() does.
            values["due"] = date.today().isoformat()
        if not moving_on and ("due" in values or "repeat" in values):
            # A date or repeat set by hand becomes the day of the month the task comes back to.
            due = values["due"] if "due" in values else current["due"]
            values["repeat_day"] = date.fromisoformat(due).day if due and repeat else None
        if "due" in values or kept:
            values["put_off"] = _valid_due(changes.get("put_off"))
        if "due" in values and not values["due"]:
            # A time is on a day, so it goes with it.
            values["time"] = None
        if "list" in changes:
            values["list"] = _list_name(c, changes["list"])
            c.execute("UPDATE tasks SET list = ? WHERE parent_id = ?", (values["list"], task_id))
        if "priority" in changes:
            values["priority"] = _valid_priority(changes["priority"])
        if "parent_id" in changes:
            values["parent_id"] = _valid_parent(c, task_id, changes["parent_id"])
        if changes.get("done") is not None:
            values |= {"done": int(bool(changes["done"])), "done_at": now() if changes["done"] else None}
            if changes["done"]:
                # Finishing a task finishes what's under it.
                # They share its time, which is how untick knows them from ones finished earlier.
                c.execute("UPDATE tasks SET done = 1, done_at = ?, updated_at = ? WHERE parent_id = ? AND done = 0",
                          (values["done_at"], now(), task_id))
        if values:
            c.execute(f"UPDATE tasks SET {', '.join(f'{column} = ?' for column in values)}, updated_at = ? WHERE id = ?",
                      (*values.values(), now(), task_id))
        if "text" in values:
            renames.in_task(c, task_id, values["text"])
    return get(task_id)


@_wherever_it_is
def untick(task_id: str, due: str | None) -> dict:
    """Take back a tick, as if it never happened: the task is open again with what was finished along with it. A
    repeating one goes back to `due`, the date it had, and loses the done copy the tick left."""
    due = _valid_due(due)
    with transaction() as c:
        current = c.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not current:
            raise NotFound(task_id)
        if current["done"]:
            c.execute("UPDATE tasks SET done = 0, done_at = NULL, updated_at = ? WHERE id = ? OR (parent_id = ? AND done_at = ?)",
                      (now(), task_id, task_id, current["done_at"]))
        elif current["repeat"] and current["due"] != due:
            # Without a copy for that date it wasn't ticked then, or that is already taken back.
            copy = c.execute("SELECT id FROM tasks WHERE done = 1 AND created_at = ? AND text = ? AND due IS ? "
                             "ORDER BY done_at DESC LIMIT 1", (current["created_at"], current["text"], due)).fetchone()
            if copy:
                c.execute("DELETE FROM tasks WHERE id = ?", (copy["id"],))
                c.execute("UPDATE tasks SET due = ?, updated_at = ? WHERE id = ?", (due, now(), task_id))
    return get(task_id)


def _log_done(c: sqlite3.Connection, task_id: str) -> None:
    """Keep a done copy of a repeating task, for the time it was just done."""
    ts, copy = now(), new_id()
    c.execute(
        "INSERT INTO tasks (id, text, due, time, list, done, done_at, item_id, link, link_title, created_at, updated_at) "
        "SELECT ?, text, due, time, list, 1, ?, item_id, link, link_title, created_at, ? FROM tasks WHERE id = ?",
        (copy, ts, ts, task_id))
    c.execute("INSERT INTO mention_links SELECT ?, target, name FROM mention_links WHERE holder = ?", (copy, task_id))


def _next_from_today(due: date, repeat: str, day: int | None) -> date:
    """The next date after today that a task due then comes round."""
    today = date.today()
    day = day or due.day
    due = next_due(due, repeat, day)
    while due <= today:
        due = next_due(due, repeat, day)
    return due


@_wherever_it_is
def delete(task_id: str) -> None:
    with connect() as c:
        c.execute("DELETE FROM tasks WHERE id = ? OR parent_id = ?", (task_id, task_id))


def clear_done() -> int:
    with connect() as c:
        # A done task with an open subtask stays, or the subtask would point at nothing.
        return c.execute(
            """DELETE FROM tasks WHERE done = 1
               AND id NOT IN (SELECT parent_id FROM tasks WHERE done = 0 AND parent_id IS NOT NULL)""").rowcount
