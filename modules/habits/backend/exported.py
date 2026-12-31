"""Habits and the days they were done as tables, for the export."""

from app.db import connect
from app.export import Files, Part, table
from app.portable import Kept


def _write() -> Files:
    with connect() as c:
        habits = c.execute("SELECT name, cue, per_week, time, created_at, archived_at FROM habits "
                           "ORDER BY archived_at IS NOT NULL, position").fetchall()
        # A day with only some of its times done has a row for each.
        days = c.execute("""SELECT d.day, h.name, '' AS time FROM habit_days d JOIN habits h ON h.id = d.habit_id
                            UNION ALL SELECT p.day, h.name, p.time FROM habit_parts p JOIN habits h ON h.id = p.habit_id
                            ORDER BY 1 DESC, 2, 3""").fetchall()
    yield "Habits/Habits.csv", table(("Habit", "When", "Days a week", "Times", "Started", "Stopped"), habits)
    if days:
        yield "Habits/Days done.csv", table(("Day", "Habit", "Only at"), days)


part = Part("habits", "Habits", "Each habit and the days you did it", ("habits",), _write, (
    Kept("habits", order="position", called="Habits"),
    Kept("habit_days", refs={"habit_id": "habits"}, with_new="habit_id"),
    Kept("habit_parts", refs={"habit_id": "habits"}, with_new="habit_id"),
))
