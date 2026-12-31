"""Habits: small things done most days, each tied to something already done (its cue), and the days they were done.

There are no streaks. A missed day breaks nothing, past days can be filled in, and a habit can aim for every day or
a few days a week. Each can have a time of day it belongs to; an empty one means nobody has chosen, and the page goes by
the habit's words. One with several times is ticked at each, and its day counts once all of them are done.
"""

import json

from app.db import connect, day_of, kv_get, new_id, now, transaction


TIMES = ("morning", "afternoon", "evening")


def times_of(time: str) -> list[str]:
    """The times of day in a habit's `time` ("morning,evening"), in order. None for "any" or not chosen."""
    said = time.split(",")
    return [t for t in TIMES if t in said]


def _adopt_daily_focus() -> None:
    """Habits kept on Home's former Daily focus card become habits here, with the day they were last ticked."""
    if not kv_get("daily_focus"):
        return
    with transaction() as c:
        row = c.execute("SELECT value FROM kv WHERE key = 'daily_focus'").fetchone()
        if not row:
            return
        focus = json.loads(row["value"])
        for n, h in enumerate(focus.get("habits", [])):
            hid = new_id()
            c.execute("INSERT INTO habits (id, name, position, created_at) VALUES (?, ?, ?, ?)",
                      (hid, h["text"], n, now()))
            if focus.get("day") and h["id"] in focus.get("done", []):
                c.execute("INSERT INTO habit_days (habit_id, day) VALUES (?, ?)", (hid, focus["day"]))
        c.execute("DELETE FROM kv WHERE key = 'daily_focus'")


def list_all(since: str) -> list[dict]:
    """Habits being kept, oldest first, each with the days done on or after `since`, the times ticked on days
    only partly done (`parts`), its total of days done, `started`: when it was added or first done, whichever is
    earlier (past days can be filled in), and `earlier`: how much was done in each week before `since`, by its Monday."""
    _adopt_daily_focus()
    with connect() as c:
        rows = c.execute(
            """SELECT h.id, h.name, h.cue, h.per_week, h.time, h.created_at,
                      (SELECT count(*) FROM habit_days d WHERE d.habit_id = h.id) AS total,
                      min(date(h.created_at, 'localtime'),
                          coalesce((SELECT min(day) FROM habit_days d WHERE d.habit_id = h.id), '9999'),
                          coalesce((SELECT min(day) FROM habit_parts p WHERE p.habit_id = h.id), '9999')) AS started
               FROM habits h WHERE h.archived_at IS NULL ORDER BY h.position, h.created_at""").fetchall()
        days: dict[str, list[str]] = {}
        for r in c.execute("SELECT habit_id, day FROM habit_days WHERE day >= ? ORDER BY day", (since,)):
            days.setdefault(r["habit_id"], []).append(r["day"])
        parts: dict[str, dict[str, list[str]]] = {}
        for r in c.execute("SELECT habit_id, day, time FROM habit_parts WHERE day >= ? ORDER BY day", (since,)):
            parts.setdefault(r["habit_id"], {}).setdefault(r["day"], []).append(r["time"])
        earlier = _weeks_before(c, since, {r["id"]: len(times_of(r["time"])) or 1 for r in rows})
    return [{**dict(r), "days": days.get(r["id"], []), "parts": parts.get(r["id"], {}),
             "earlier": earlier.get(r["id"], {})} for r in rows]


def _weeks_before(c, since: str, times: dict[str, int]) -> dict[str, dict[str, float]]:
    """The days each habit was done in every week before `since`, by the week's Monday. A day only partly done counts
    for its share of the habit's `times` a day."""
    weeks: dict[str, dict[str, float]] = {}
    for table in ("habit_days", "habit_parts"):
        for r in c.execute(f"""SELECT habit_id, date(day, 'weekday 0', '-6 days') AS monday, count(*) AS n
                               FROM {table} WHERE day < ? GROUP BY 1, 2""", (since,)):
            if r["habit_id"] in times:
                of = weeks.setdefault(r["habit_id"], {})
                share = 1 if table == "habit_days" else times[r["habit_id"]]
                of[r["monday"]] = of.get(r["monday"], 0) + r["n"] / share
    return weeks


def get(habit_id: str) -> dict | None:
    with connect() as c:
        r = c.execute("SELECT id, name, cue, per_week, time, created_at, archived_at FROM habits WHERE id = ?",
                      (habit_id,)).fetchone()
    return dict(r) if r else None


def create(name: str, cue: str, per_week: int, time: str = "") -> dict:
    """A new habit, or the one already kept under this name: a second tap of Add, or the same habit added from
    two devices, shouldn't leave two of it to tick."""
    hid = new_id()
    with transaction() as c:
        same = c.execute("SELECT id FROM habits WHERE archived_at IS NULL AND lower(name) = lower(?)",
                         (name,)).fetchone()
        if not same:
            position = c.execute("SELECT coalesce(max(position), -1) + 1 FROM habits").fetchone()[0]
            c.execute("INSERT INTO habits (id, name, cue, per_week, time, position, created_at) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?)", (hid, name, cue, per_week, time, position, now()))
    if same:
        return next(h for h in list_all("9999") if h["id"] == same["id"])
    habit = get(hid)
    return {**habit, "days": [], "parts": {}, "earlier": {}, "total": 0, "started": day_of(habit["created_at"])}


def update(habit_id: str, changes: dict) -> bool:
    fields = {k: v for k, v in changes.items() if k in ("name", "cue", "per_week", "time")}
    if "archived" in changes:
        fields["archived_at"] = now() if changes["archived"] else None
    if not fields:
        return get(habit_id) is not None
    with transaction() as c:
        cur = c.execute(f"UPDATE habits SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                        [*fields.values(), habit_id])
        if cur.rowcount and "time" in fields:
            _count_finished_days(c, habit_id, times_of(fields["time"]))
    return cur.rowcount > 0


def delete(habit_id: str) -> bool:
    """Removes a habit and every day it was done, for good. Stopping it (`archived`) keeps them."""
    with transaction() as c:
        return c.execute("DELETE FROM habits WHERE id = ?", (habit_id,)).rowcount > 0


def _parts(c, habit_id: str) -> dict[str, set[str]]:
    parts: dict[str, set[str]] = {}
    for r in c.execute("SELECT day, time FROM habit_parts WHERE habit_id = ?", (habit_id,)):
        parts.setdefault(r["day"], set()).add(r["time"])
    return parts


def _count_finished_days(c, habit_id: str, times: list[str]) -> None:
    """With a time dropped, days that were only missing that one are now done."""
    for day, ticked in _parts(c, habit_id).items():
        if ticked.issuperset(times):
            c.execute("DELETE FROM habit_parts WHERE habit_id = ? AND day = ?", (habit_id, day))
            c.execute("INSERT OR IGNORE INTO habit_days (habit_id, day) VALUES (?, ?)", (habit_id, day))


def set_day(habit_id: str, day: str, done: bool, time: str = "") -> bool:
    """Ticks or unticks a day, or only one `time` of it when the habit has several."""
    habit = get(habit_id)
    if habit is None:
        return False
    times = times_of(habit["time"])
    with transaction() as c:
        ticked: set[str] = set()
        if len(times) > 1 and time in times:
            whole = c.execute("SELECT 1 FROM habit_days WHERE habit_id = ? AND day = ?", (habit_id, day)).fetchone()
            ticked = set(times) if whole else _parts(c, habit_id).get(day, set())
            ticked = ticked | {time} if done else ticked - {time}
            done = ticked.issuperset(times)
        c.execute("DELETE FROM habit_parts WHERE habit_id = ? AND day = ?", (habit_id, day))
        if not done:
            c.executemany("INSERT INTO habit_parts (habit_id, day, time) VALUES (?, ?, ?)",
                          [(habit_id, day, t) for t in ticked])
        if done:
            c.execute("INSERT OR IGNORE INTO habit_days (habit_id, day) VALUES (?, ?)", (habit_id, day))
        else:
            c.execute("DELETE FROM habit_days WHERE habit_id = ? AND day = ?", (habit_id, day))
    return True
