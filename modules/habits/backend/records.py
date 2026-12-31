"""Habits and the days they were done, for search and Ask ("when did I last go running?")."""

from app.db import connect, day_of
from app.records import like

from .habits import times_of


def records(words: list[str]) -> list[dict]:
    where, params = like(["name", "cue"], words)
    with connect() as c:
        rows = c.execute(f"SELECT id, name, cue, per_week, time, created_at, archived_at FROM habits WHERE {where}",
                         params).fetchall()
        found = []
        for h in rows:
            days = [d["day"] for d in c.execute("SELECT day FROM habit_days WHERE habit_id = ? ORDER BY day DESC "
                                                "LIMIT 60", (h["id"],))]
            count = c.execute("SELECT COUNT(*) FROM habit_days WHERE habit_id = ?", (h["id"],)).fetchone()[0]
            detail = [f"Habit, aiming for {h['per_week']} days a week, tracked since {day_of(h['created_at'])}"]
            if h["cue"]:
                detail.append(f"Cue: {h['cue']}")
            if times := times_of(h["time"]):
                detail.append(f"Done in the {' and '.join(times)}")
            if h["archived_at"]:
                detail.append(f"Stopped tracking on {day_of(h['archived_at'])}")
            detail.append(f"Done on {count} days" + (f"; most recently: {', '.join(days)}" if days else ""))
            partly = c.execute("SELECT day, group_concat(time, ' and ') AS times FROM habit_parts WHERE habit_id = ? "
                               "GROUP BY day ORDER BY day DESC LIMIT 60", (h["id"],)).fetchall()
            if partly:
                detail.append("Done only in part: " + ", ".join(f"{p['day']} ({p['times']})" for p in partly))
            found.append({"kind": "habit", "id": h["id"], "title": h["name"], "date": max([*days[:1], *(p["day"] for p in partly[:1])], default=None),
                          "text": "\n".join(detail), "link": f"/habits?habit={h['id']}"})
    return found
