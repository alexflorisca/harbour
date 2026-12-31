"""Meals planned or eaten, for search and Ask ("when did we last have lasagne?"). Recipes are notes already."""

from app.db import connect
from app.records import like


def records(words: list[str]) -> list[dict]:
    where, params = like(["i.title"], words)
    with connect() as c:
        rows = c.execute(f"""SELECT m.id, m.day, m.scale, i.id AS item_id, i.title FROM meal_plan m
                             JOIN items i ON i.id = m.item_id AND i.trashed_at IS NULL
                             WHERE {where} ORDER BY m.day DESC LIMIT {100 if words else 100000}""", params).fetchall()
    return [{"kind": "meal", "id": r["id"], "title": r["title"] or "Recipe", "date": r["day"],
             "text": f"On the meal plan for {r['day']}" + (f", {r['scale']:g}× the recipe" if r["scale"] != 1 else ""),
             "link": f"/?item={r['item_id']}"} for r in rows]
