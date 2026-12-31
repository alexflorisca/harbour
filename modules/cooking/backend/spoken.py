"""Meals planned by speaking or typing: "let's have the lentil soup for dinner on Thursday"."""

import re
from datetime import date

from app import quickadd
from app.db import connect
from app.spoken import Spoken, Typed, as_day, day_and_time, named

from . import mealplan, recipes, shopping

_MEAL = re.compile(
    r"^(?:(?:we'll|we will|i'll|i will|we're|we are) )?(?:plan|put|add|have|having|cook|make|eat) (?P<what>.+?)"
    r"(?: for (?:dinner|supper|tea|lunch)| (?:to|on|in) (?:the|my|our) meal plan)\b(?P<when>.*)$", re.IGNORECASE)


def _titles() -> list[tuple[str, dict]]:
    with connect() as c:
        rows = c.execute(
            """SELECT i.id, i.title FROM items i JOIN item_tags it ON it.item_id = i.id JOIN tags t ON t.id = it.tag_id
               WHERE t.name = ? AND i.trashed_at IS NULL""", (recipes.TAG,)).fetchall()
    return [(r["title"] or "", dict(r)) for r in rows]


def _read(request: str) -> list[dict]:
    if not (m := _MEAL.match(request)):
        return []
    said = quickadd.parse(m["what"] + " " + m["when"])
    recipe = named(said["text"], _titles())
    if not recipe:
        return []
    return [_meal(recipe, said["due"] or date.today().isoformat())]


def _meal(recipe: dict, day: str) -> dict:
    return {"text": recipe["title"], "detail": day_and_time(day), "recipe": recipe["id"], "day": day}


def _save(action: dict) -> None:
    mealplan.add(action["day"], action["recipe"])
    shopping.follow(action["day"])


spoken = Spoken(kind="meal", label="Meal", read=_read, save=_save)


# ---------- typed ----------


def _typed(f: dict) -> dict | None:
    recipe = named(f["name"], _titles())
    return _meal(recipe, as_day(f["day"]) or date.today().isoformat()) if recipe else None


typed = (
    Typed(kind="meal", label="Meal", read=_typed, save=_save, names=lambda: [title for title, _ in _titles()], what=(
        "one of the recipes listed is to be cooked on a day. name is the recipe, exactly as listed; day is when")),
)
