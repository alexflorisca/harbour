"""Where plant names and care come from.

- Naming a plant from a photo: Pl@ntNet (my.plantnet.org), a botanical research project's identification API, free
  for personal use at 500 identifications a day. Without its key, Claude looks at the photo when Harbour has Claude.
- Care: Perenual (perenual.com), a plant database with watering, light and care level per species, free for personal
  use with a key. Without its key, or for a plant it doesn't know, Claude writes the care when Harbour has Claude,
  and otherwise a plain houseplant routine is used.

Keys are pasted into Plants → Settings and kept in the library's settings (kv), never sent to the web app.
"""

import logging
import re

import httpx

from app import ai
from app.db import kv_get, kv_set

log = logging.getLogger(__name__)

PLANTNET = "https://my-api.plantnet.org/v2/identify/all"
PERENUAL = "https://perenual.com/api/v2"
TIMEOUT = 20
KEYS = {"plantnet": "plants_plantnet_key", "perenual": "plants_perenual_key"}
# Pl@ntNet scores below this are shown as a guess, with the other likely plants offered.
SURE = 0.35
# When nothing better is known.
BASIC_DAYS = 7


class Unavailable(RuntimeError):
    """A source couldn't be reached or refused the key."""


def key(name: str) -> str | None:
    return kv_get(KEYS[name]) or None


def set_key(name: str, value: str | None) -> None:
    kv_set(KEYS[name], (value or "").strip() or None)


def forget_keys(conn) -> None:
    conn.executemany("DELETE FROM kv WHERE key = ?", [(k,) for k in KEYS.values()])


# ---------- naming ----------


def _candidate(r: dict) -> dict:
    sp = r.get("species") or {}
    common = [n for n in sp.get("commonNames") or [] if n]
    scientific = sp.get("scientificNameWithoutAuthor") or sp.get("scientificName") or ""
    return {"name": _title(common[0]) if common else scientific, "scientific": scientific,
            "score": round(float(r.get("score") or 0), 3)}


def _title(name: str) -> str:
    return name[:1].upper() + name[1:]


def identify_plantnet(jpeg: bytes, api_key: str) -> list[dict]:
    """Likely plants for a photo, most likely first; empty when Pl@ntNet sees no plant it knows."""
    try:
        res = httpx.post(PLANTNET, params={"api-key": api_key, "lang": "en", "nb-results": 4},
                         files={"images": ("plant.jpg", jpeg, "image/jpeg")}, data={"organs": "auto"}, timeout=TIMEOUT)
    except httpx.HTTPError as e:
        raise Unavailable("Pl@ntNet couldn't be reached.") from e
    if res.status_code == 404:
        return []
    if res.status_code in (401, 403):
        raise Unavailable("Pl@ntNet didn't accept the key.")
    if res.status_code == 429:
        raise Unavailable("Pl@ntNet's daily limit is used up. It resets overnight.")
    if res.status_code >= 500:
        raise Unavailable("Pl@ntNet isn't working right now. Try again later.")
    if res.status_code >= 400:
        raise Unavailable("Pl@ntNet couldn't use that photo. Try another.")
    return [_candidate(r) for r in res.json().get("results", [])[:4]]


NAME_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "scientific": {"type": "string"},
                               "score": {"type": "number"}},
                "required": ["name", "scientific", "score"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["candidates"],
    "additionalProperties": False,
}


def identify_claude(jpeg: bytes) -> list[dict]:
    found = ai.ask_json(
        system="You identify plants from photos for a home plant care list. Give up to three likely species, most "
               "likely first, each with its everyday English name (as a garden centre would label it), its scientific "
               "name, and a confidence from 0 to 1. No plant in the photo: no candidates.",
        content=[ai.jpeg_block(jpeg), {"type": "text", "text": "Which plant is this?"}],
        schema=NAME_SCHEMA, max_tokens=1000, read_cut_off=True)
    if found is None:
        return []
    return [{"name": _title(c["name"].strip()), "scientific": c["scientific"].strip(),
             "score": max(0.0, min(1.0, float(c["score"])))} for c in found["candidates"][:3] if c["name"].strip()]


def identify(jpeg: bytes) -> tuple[list[dict], str | None]:
    """Likely plants for a photo and who named them ("plantnet", "claude"), or ([], None) when nobody can."""
    if api_key := key("plantnet"):
        try:
            return identify_plantnet(jpeg, api_key), "plantnet"
        except Unavailable as e:
            log.warning("plants: %s", e)
            if not ai.sees():
                raise
    if ai.sees():
        try:
            return identify_claude(jpeg), "claude"
        except Exception as e:  # noqa: BLE001 - a failed guess leaves the plant to be named by hand
            log.warning("plants: the AI couldn't name the plant: %s", e)
    return [], None


# ---------- care ----------


def _known(value) -> bool:
    # Perenual's free plan answers some fields with an upgrade message instead of a value.
    return bool(value) and not (isinstance(value, str) and ("Upgrade" in value or "subscription" in value))


def _days(benchmark: dict | None, watering: str | None) -> int:
    """Days between checks, from Perenual's "7-10 days" benchmark or its watering word."""
    if benchmark and _known(benchmark.get("value")):
        nums = [int(n) for n in re.findall(r"\d+", str(benchmark["value"]))]
        unit = str(benchmark.get("unit") or "days").lower()
        if nums:
            # The early end of the range: checking costs nothing, and a dry pot gets watered.
            days = nums[0] * (7 if unit.startswith("week") else 1)
            return max(2, min(days, 30))
    return {"frequent": 4, "average": 7, "minimum": 14, "none": 21}.get((watering or "").lower(), BASIC_DAYS)


def _sentence(text: str, limit: int = 240) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    first = re.split(r"(?<=[.!?])\s", text)
    out = first[0] if first else ""
    if len(first) > 1 and len(out) + len(first[1]) < limit:
        out += " " + first[1]
    return out[:limit]


LIGHT = {"full sun": "full sun", "part shade": "part shade", "part sun/part shade": "part sun or part shade",
         "filtered shade": "filtered light", "full shade": "shade", "sun-part shade": "sun or part shade"}


def _light(sunlight) -> str:
    if not isinstance(sunlight, list):
        return ""
    words = [LIGHT.get(s.lower(), s.lower()) for s in sunlight if _known(s)]
    if not words:
        return ""
    text = " or ".join(dict.fromkeys(words))
    return text[:1].upper() + text[1:]


def _perenual(path: str, api_key: str, **params) -> dict:
    try:
        res = httpx.get(PERENUAL + path, params={"key": api_key, **params}, timeout=TIMEOUT)
    except httpx.HTTPError as e:
        raise Unavailable("Perenual couldn't be reached.") from e
    if res.status_code in (401, 403):
        raise Unavailable("Perenual didn't accept the key.")
    if res.status_code == 429:
        raise Unavailable("Perenual's daily limit is used up.")
    if res.status_code >= 500:
        raise Unavailable("Perenual isn't working right now. Try again later.")
    if res.status_code >= 400:
        raise Unavailable("Perenual couldn't look that plant up.")
    return res.json()


def _perenual_find(scientific: str, name: str, api_key: str) -> dict | None:
    """Perenual's closest species, as its list gives it (id, names)."""
    for q in dict.fromkeys(filter(None, [scientific, " ".join(scientific.split()[:2]), name])):
        found = next(iter(_perenual("/species-list", api_key, q=q).get("data") or []), None)
        if found:
            return found
    return None


def care_perenual(scientific: str, name: str, api_key: str) -> dict | None:
    """Care from Perenual for the closest species it has, or None for a plant it doesn't know."""
    found = _perenual_find(scientific, name, api_key)
    if not found:
        return None
    d = _perenual(f"/species/details/{found['id']}", api_key)
    days = _days(d.get("watering_general_benchmark"), d.get("watering"))
    pets = d.get("poisonous_to_pets")
    return {
        "source": "perenual",
        "summary": _sentence(d.get("description") or "") if _known(d.get("description")) else "",
        "water": f"Check every {days} days. Water when the top few centimetres of soil are dry.",
        "water_days": days,
        "light": _light(d.get("sunlight")),
        "level": str(d.get("care_level") or "").capitalize() if _known(d.get("care_level")) else "",
        "pets": ("Harmful to pets" if pets else "Safe for pets") if pets in (0, 1, True, False) else "",
        "tips": [],
        "matched": (d.get("scientific_name") or [found.get("common_name")])[0] if _known(d.get("scientific_name")) else "",
    }


CARE_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "water_days": {"type": "integer"},
        "water": {"type": "string"},
        "light": {"type": "string"},
        "level": {"type": "string", "enum": ["Low", "Medium", "High"]},
        "pets": {"type": "string"},
        "tips": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "water_days", "water", "light", "level", "pets", "tips"],
    "additionalProperties": False,
}


def care_claude(name: str, scientific: str) -> dict:
    c = ai.ask_json(
        system="You write succinct care for a houseplant or garden plant, for a calm home app, in British English. "
               "summary: one sentence on what the plant likes. water_days: days between checking the soil, indoors, "
               "in a typical home. water: one sentence on how and when to water. light: a few words. level: how much "
               "care it needs. pets: 'Safe for pets' or 'Harmful to pets' (cats and dogs). tips: at most three short "
               "tips (humidity, feeding, winter), each under 15 words.",
        content=f"{name} ({scientific})" if scientific else name, schema=CARE_SCHEMA,
        max_tokens=1500, read_cut_off=True)
    return {**c, "source": "claude", "water_days": max(2, min(int(c["water_days"]), 30)), "tips": c["tips"][:3],
            "matched": ""}


def basic_care() -> dict:
    return {"source": "basic", "summary": "", "water_days": BASIC_DAYS,
            "water": "Check weekly. Water when the top few centimetres of soil are dry.",
            "light": "Bright, indirect light suits most houseplants", "level": "", "pets": "", "tips": [], "matched": ""}


def care(name: str, scientific: str) -> dict:
    """Care for a plant from the best source available."""
    if api_key := key("perenual"):
        try:
            if found := care_perenual(scientific, name, api_key):
                return found
        except Unavailable as e:
            log.warning("plants: %s", e)
    if ai.available():
        try:
            return care_claude(name, scientific)
        except Exception as e:  # noqa: BLE001 - care can still be the plain routine
            log.warning("plants: Claude couldn't write care: %s", e)
    return basic_care()
