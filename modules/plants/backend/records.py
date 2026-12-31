"""Plants and their care, for search and Ask ("when did I last water the fern?")."""

import json

from app.db import connect, day_of
from app.records import like

from . import plants


def records(words: list[str]) -> list[dict]:
    where, params = like(["name", "scientific"], words)
    with connect() as c:
        rows = c.execute(f"SELECT id, name, scientific, quantity, care, water_days, last_watered, created_at, "
                         f"{plants.TICKED} AS ticked FROM plants p WHERE {where}", params).fetchall()
    found = []
    for p in rows:
        watered = plants.last_watered(p["last_watered"], p["ticked"])
        named = f" ({p['scientific']})" if p["scientific"] else ""
        detail = [f"Plant{named}, added {day_of(p['created_at'])}"]
        if p["quantity"] > 1:
            detail.append(f"How many: {p['quantity']}")
        if p["water_days"]:
            detail.append(f"Water every {p['water_days']} days")
        if watered:
            detail.append(f"Last watered: {watered}")
        try:
            care = json.loads(p["care"] or "{}")
        except ValueError:
            care = {}
        for key, value in care.items() if isinstance(care, dict) else []:
            if isinstance(value, str | int | float) and value != "":
                detail.append(f"{key.replace('_', ' ').capitalize()}: {value}")
        found.append({"kind": "plant", "id": p["id"], "title": p["name"] or p["scientific"] or "Plant",
                      "date": watered, "text": "\n".join(detail), "link": f"/plants?plant={p['id']}"})
    return found
