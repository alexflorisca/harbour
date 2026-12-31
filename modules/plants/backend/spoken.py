"""Watering noted by speaking or typing: "I watered the fern", "I've watered all the plants". Typed, new plants too."""

import re

from app.spoken import Spoken, Typed, named

from . import plants

_WATERED = re.compile(r"^(?:i(?:'ve| have)?(?: just)? )?watered (?P<what>.+?)(?: today| just now)?[.!]*$", re.IGNORECASE)
_ALL = re.compile(r"^(?:all )?(?:of )?(?:the |my |our )?plants$|^(?:all|everything|them all)$", re.IGNORECASE)


def _read(request: str) -> list[dict]:
    if not (m := _WATERED.match(request)):
        return []
    mine = plants.list_all()
    if _ALL.match(m["what"]):
        found = mine
    else:
        plant = named(m["what"], [(p["name"], p) for p in mine])
        found = [plant] if plant else []
    return [_was_watered(p) for p in found]


def _was_watered(plant: dict) -> dict:
    return {"text": plant["name"], "detail": "Watered today", "plant": plant["id"]}


def _save(action: dict) -> None:
    plants.watered(action["plant"])


spoken = Spoken(kind="plant", label="Plant", read=_read, save=_save)


# ---------- typed ----------


def _water(f: dict) -> dict | None:
    plant = named(f["name"], [(p["name"], p) for p in plants.list_all()])
    return _was_watered(plant) if plant else None


def _new(f: dict) -> dict | None:
    return {"text": f["text"][:100], "detail": "Care and a watering reminder follow"} if f["text"] else None


def _save_new(action: dict) -> None:
    plants.add(None, action["text"][:100])


typed = (
    Typed(kind="plant", label="Plant", read=_water, save=_save, names=lambda: [p["name"] for p in plants.list_all()], what=(
        "one of the plants listed was watered today. name is the plant, exactly as listed. One action for each plant")),
    Typed(kind="new_plant", label="New plant", read=_new, save=_save_new, what=(
        "a plant they have at home and want to keep track of. text is what kind it is")),
)
