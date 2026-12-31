"""Habits ticked by speaking or typing: "I did my stretches", "mark reading as done". Typed, new ones too."""

import re
from datetime import date, datetime, timedelta

from app.spoken import Spoken, Typed, as_day, day_and_time, named

from . import habits

_DID = re.compile(
    r"^(?:i(?:'ve| have)?(?: just)? (?:did|done|finished|completed)|(?:mark|tick|check)(?: off)?) (?P<what>.+?)"
    r"(?: (?:as )?(?:done|complete|completed|off))?"
    r"(?P<when> today| yesterday| this (?:morning|afternoon|evening)| tonight)?[.!]*$", re.IGNORECASE)

_BEGINS = {"morning": 0, "afternoon": 12, "evening": 17}


def _time_meant(habit: dict, when: str) -> str:
    """Which of a habit's several times was done: the one said, or else the one it is now. Empty for all of them."""
    times = habits.times_of(habit["time"])
    if len(times) < 2 or when == "yesterday":
        return ""
    said = "evening" if when == "tonight" else when.removeprefix("this ")
    if said in times:
        return said
    begun = [t for t in times if _BEGINS[t] <= datetime.now().hour]
    return begun[-1] if begun else times[0]


def _read(request: str) -> list[dict]:
    if not (m := _DID.match(request)):
        return []
    when = (m["when"] or "").strip().lower()
    day = date.today() - timedelta(days=1 if when == "yesterday" else 0)
    habit = named(m["what"], [(h["name"], h) for h in habits.list_all("9999")])
    if not habit:
        return []
    return [_done(habit, day, _time_meant(habit, when))]


def _done(habit: dict, day: date, time: str) -> dict:
    return {"text": habit["name"], "detail": f"Done {f'this {time}' if time else day_and_time(day.isoformat()).lower()}",
            "habit": habit["id"], "day": day.isoformat(), "time": time}


def _save(action: dict) -> None:
    if not habits.set_day(action["habit"], date.fromisoformat(action["day"]).isoformat(), True, action.get("time", "")):
        raise ValueError("no such habit")


spoken = Spoken(kind="habit", label="Habit", read=_read, save=_save)


# ---------- typed ----------


def _tick(f: dict) -> dict | None:
    habit = named(f["name"], [(h["name"], h) for h in habits.list_all("9999")])
    day = date.fromisoformat(as_day(f["day"]) or date.today().isoformat())
    if not habit or day > date.today():
        return None
    times = habits.times_of(",".join(f["times"]))
    if day != date.today():
        # Of a habit with several times a day, all of them, or the one that was said.
        time = times[0] if len(times) == 1 and times[0] in habits.times_of(habit["time"]) and len(habits.times_of(habit["time"])) > 1 else ""
        return {**_done(habit, day, ""), "time": time}
    return _done(habit, day, _time_meant(habit, f"this {times[0]}" if len(times) == 1 else ""))


def _new(f: dict) -> dict | None:
    if not f["text"]:
        return None
    times = habits.times_of(",".join(f["times"]))
    per_week = f["per_week"] if 1 <= f["per_week"] <= 7 else 7
    detail = " · ".join(["Every day" if per_week == 7 else f"{per_week} times a week" if per_week > 1 else "Once a week",
                         *([", ".join(times).capitalize()] if times else [])])
    return {"text": f["text"][:120], "detail": detail, "per_week": per_week, "time": ",".join(times)}


def _save_new(action: dict) -> None:
    habits.create(action["text"][:120], "", action["per_week"], action["time"])


typed = (
    Typed(kind="habit", label="Habit", read=_tick, save=_save, names=lambda: [h["name"] for h in habits.list_all("9999")], what=(
        "one of the habits listed was done. name is the habit, exactly as listed; day if it wasn't today; times if they say "
        "when in the day")),
    Typed(kind="new_habit", label="New habit", read=_new, save=_save_new, what=(
        "a new habit to keep, when they call it a habit. text is its name; per_week is how many days a week (7 for every day); "
        "times is when in the day")),
)
