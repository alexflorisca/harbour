"""Adding up amounts, and saying them in the units the person chose: metric unless they ask for imperial.

What a recipe measures by the cup is bought by weight, so "1 cup rice" is 190 g of it, while milk is in millilitres.
Spoons stay spoons, as they are used with either. Settings has the choice; frontend units.ts does the same for a recipe."""

from collections import defaultdict
from typing import Literal

from .aisles import grams_per_cup
from .db import kv_get, kv_set
from .ingredients import UNITS, Need, plural

Units = Literal["metric", "imperial"]
KEY = "units"

G_PER_OZ, OZ_PER_LB = 28.35, 16
ML_PER_CUP, ML_PER_QUART = 240, 946
ML_PER_TSP, ML_PER_TBSP = 4.93, 14.79
SPOONS = {"tsp", "tbsp"}
METRIC = {"g", "kg", "ml", "l", "cm"}

NICE = [(0, ""), (1 / 4, "¼"), (1 / 3, "⅓"), (1 / 2, "½"), (2 / 3, "⅔"), (3 / 4, "¾"), (1, "")]


def units() -> Units:
    return "imperial" if kv_get(KEY) == "imperial" else "metric"


def set_units(chosen: Units) -> None:
    from . import modules

    kv_set(KEY, chosen)
    modules.units_changed()


def fmt(n: float) -> str:
    if n >= 10:
        return str(round(n))
    whole = int(n)
    value, glyph = min(NICE, key=lambda v: abs(v[0] - (n - whole)))
    whole += value == 1
    return f"{whole or ''}{glyph}" or "¼"


def _decimal(n: float, places: int) -> str:
    text = f"{n:.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _metric(base: float, small: str, large: str, exact: bool) -> str:
    """Grams or millilitres. One worked out from cups or ounces is rounded, as it was never exact."""
    if base >= 995:
        many = large == "litre" and round(base, -1) != 1000
        return f"{_decimal(base / 1000, 2 if exact else 1)} {large}{'s' if many else ''}"
    n = base if exact else round(base / 5) * 5 or base
    return f"{_decimal(n, 0 if n >= 10 else 1)} {small}"


def _mass(g: float, wanted: Units, exact: bool) -> str:
    if wanted == "metric":
        return _metric(g, "g", "kg", exact)
    oz = g / G_PER_OZ
    return f"{fmt(oz / OZ_PER_LB)} lb" if oz >= OZ_PER_LB - 0.5 else f"{fmt(oz)} oz"


def _volume(ml: float, wanted: Units, exact: bool) -> str:
    if wanted == "metric":
        return _metric(ml, "ml", "litre", exact)
    show, n = ("quart", ml / ML_PER_QUART) if ml >= ML_PER_QUART else ("cup", ml / ML_PER_CUP)
    return f"{fmt(n)} {show}{'s' if n > 1.12 else ''}"


def _spoons(needs: list[Need]) -> str:
    if len({n.unit for n in needs}) == 1:
        return f"{fmt(sum(n.quantity for n in needs))} {UNITS[needs[0].unit][2]}"
    ml = sum(n.quantity * UNITS[n.unit][1] for n in needs)
    return f"{fmt(ml / ML_PER_TBSP)} tbsp" if ml >= ML_PER_TBSP * 0.99 else f"{fmt(ml / ML_PER_TSP)} tsp"


def _length(cm: float, wanted: Units) -> str:
    return f"{_decimal(cm, 1)} cm" if wanted == "metric" else f"{fmt(cm / 2.54)} inch"


def _measured(needs: list[Need], name: str, wanted: Units) -> list[str]:
    """What is weighed, poured or measured, as few amounts as it can be."""
    shown = {n.unit: UNITS[n.unit][2] for n in needs}
    spoons = [n for n in needs if shown[n.unit] in SPOONS]
    rest = [n for n in needs if shown[n.unit] not in SPOONS]
    if not rest:
        return [_spoons(spoons)] if spoons else []
    per_cup = grams_per_cup(name)
    # By weight as soon as some of it is, or where metric recipes would weigh it.
    weigh = per_cup and (wanted == "metric" or any(UNITS[n.unit][0] == "mass" for n in rest))
    totals = {"mass": 0.0, "volume": 0.0, "length": 0.0}
    exact = {"mass": True, "volume": True, "length": True}
    for n in [*rest, *spoons]:
        kind, size, _ = UNITS[n.unit]
        base = n.quantity * size
        if kind == "volume" and weigh and per_cup:
            exact["mass"] = False
            totals["mass"] += base * per_cup / ML_PER_CUP
        else:
            exact[kind] &= shown[n.unit] in METRIC
            totals[kind] += base
    return [text for text in (
        totals["mass"] and _mass(totals["mass"], wanted, exact["mass"]),
        totals["volume"] and _volume(totals["volume"], wanted, exact["volume"]),
        totals["length"] and _length(totals["length"], wanted)) if text]


def combine(needs: list[Need], wanted: Units | None = None) -> list[str]:
    """Shopping lines, with the same thing from different recipes or people added together where the units allow."""
    wanted = wanted or units()
    groups: dict[str, list[Need]] = defaultdict(list)
    for n in needs:
        groups[n.key or n.name.lower()].append(n)
    lines = []
    for group in groups.values():
        name = min((n.name for n in group), key=len)
        by_unit: dict[str, list[Need]] = defaultdict(list)
        for n in group:
            if n.quantity is not None:
                by_unit["measured" if n.unit in UNITS else n.unit].append(n)
        parts = []
        for unit, ns in by_unit.items():
            total = sum(n.quantity for n in ns)
            if unit == "measured":
                parts += _measured(ns, name, wanted)
            elif unit:
                parts.append(f"{fmt(total)} {plural(unit) if total > 1 else unit}")
            else:
                parts.append(fmt(total))
                if total > 1:
                    name = plural(name)
        lines.append(f"{' + '.join(parts)} {name}" if parts else name)
    return lines
