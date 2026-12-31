"""Plants: one card per kind of plant, how many of it there are, a drawing of it, its care, and a repeating task to
check and water it.

A photo is named by Pl@ntNet (or Claude), and its care looked up afterwards in a job, since that can take a while. The
card shows a drawing of the plant's kind (looks.py); the photo itself is shown only while the name is in doubt. A photo
of a kind already kept is discarded. The watering reminder is a repeating task on the Plants list, so it shows in Tasks
and on Home with everything else; ticking it there or tapping Watered on the card moves it on.
"""

import io
import json
from datetime import date, datetime, timedelta

from app import items, renames, tasks
from app.db import connect, new_id, now, transaction
from app.items import NotFound
from app.modules import Named
from app.pictures import open_picture
from app.storage import get_storage

from . import looks, sources

LIST = "Plants"
MAX_EDGE = 1280


class Unreadable(ValueError):
    pass


def photo_jpeg(data: bytes, edge: int = MAX_EDGE) -> bytes:
    """A photo, the right way up and small enough to keep and send, as a JPEG."""
    from PIL import ImageOps, UnidentifiedImageError

    try:
        img = ImageOps.exif_transpose(open_picture(data)).convert("RGB")
    except (UnidentifiedImageError, OSError) as e:
        raise Unreadable("That isn't a photo Harbour can read.") from e
    img.thumbnail((edge, edge))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=84)
    return buf.getvalue()


def _task_text(name: str) -> str:
    return f"Check and water: {name}"


def _address(plant_id: str) -> str:
    return f"/plants?plant={plant_id}"


def names() -> list[Named]:
    """Each plant that has a name yet, to pick after an @."""
    with connect() as c:
        return [Named(p["name"], _address(p["id"]), "Plant", "🪴")
                for p in c.execute("SELECT id, name FROM plants WHERE name != ? ORDER BY position", (looks.UNNAMED,))]


def task_names(shown: list[dict]) -> dict[str, tuple[str, str]]:
    """The plant each watering task is for. One ticked earlier is a copy, known by its words."""
    with connect() as c:
        plants = c.execute("SELECT id, name, task_id FROM plants").fetchall()
    by_task = {p["task_id"]: p for p in plants if p["task_id"]}
    by_text = {_task_text(p["name"]): p for p in plants}
    found = {t["id"]: by_task.get(t["id"]) or by_text.get(t["text"]) for t in shown}
    return {task_id: (p["name"], _address(p["id"])) for task_id, p in found.items() if p}


def last_watered(said: str | None, ticked: str | None) -> str | None:
    """The later of the day marked on its card and the day its task was last ticked, wherever that was."""
    return max(filter(None, (said, ticked and datetime.fromisoformat(ticked).astimezone().date().isoformat())), default=None)


def _row(r) -> dict:
    d = dict(r)
    d["care"] = json.loads(d["care"]) if d["care"] else None
    d["candidates"] = json.loads(d["candidates"] or "[]")
    d["unsure"] = bool(d["unsure"])
    d["last_watered"] = last_watered(d["last_watered"], d.pop("ticked"))
    d["photo"] = f"/api/plants/{d['id']}/photo?v={d['photo_at']}" if d["photo_key"] else None
    d["look"] = looks.of(d["name"], d["scientific"], d["look"])
    # A library from before the drawings still has the columns of its stock photos.
    for k in [k for k in d if k in ("photo_key", "photo_at") or k.startswith("picture_")]:
        d.pop(k)
    return d


# When its task was last ticked, on its card or in Tasks: a repeating task leaves a done copy each time.
TICKED = f"(SELECT max(d.done_at) FROM tasks d WHERE d.done = 1 AND d.text = '{_task_text('')}' || p.name)"
SELECT = f"""SELECT p.*, t.due AS next_check, t.repeat AS task_repeat,
                   {TICKED} AS ticked
            FROM plants p
            LEFT JOIN tasks t ON t.id = p.task_id AND t.done = 0"""


def list_all() -> list[dict]:
    with connect() as c:
        return [_row(r) for r in c.execute(f"{SELECT} ORDER BY p.position, p.created_at")]


def get(plant_id: str) -> dict:
    with connect() as c:
        r = c.execute(f"{SELECT} WHERE p.id = ?", (plant_id,)).fetchone()
    if not r:
        raise NotFound(plant_id)
    return _row(r)


def add(photo: bytes | None, name: str = "") -> dict:
    """A plant from a photo (named from it, unless `name` is given) or from a name alone. A kind already kept is
    left as it is and returned with `duplicate` set, so the photo is discarded."""
    jpeg = photo_jpeg(photo) if photo else None
    candidates, named_by = ([], None)
    if jpeg and not name:
        candidates, named_by = sources.identify(jpeg)
    best = candidates[0] if candidates else None
    scientific = best["scientific"] if best else ""
    name = name.strip() or (best["name"] if best else "")
    with transaction() as c:
        same = c.execute(
            "SELECT id FROM plants WHERE (? != '' AND scientific = ? COLLATE NOCASE) OR (? != '' AND name = ? COLLATE NOCASE)",
            (scientific, scientific, name, name)).fetchone()
        if not same:
            pid = new_id()
            position = c.execute("SELECT coalesce(max(position), -1) + 1 FROM plants").fetchone()[0]
            c.execute(
                "INSERT INTO plants (id, name, scientific, quantity, named_by, unsure, candidates, position, created_at, "
                "updated_at) VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?)",
                (pid, name or looks.UNNAMED, scientific, named_by or ("you" if name else None),
                 int(bool(best) and best["score"] < sources.SURE), json.dumps(candidates[1:]), position, now(), now()))
            if jpeg:
                _keep_photo(c, pid, jpeg)
            if name:
                looks.queue(c)
                items.enqueue(c, "plant_care", None, {"plant_id": pid}, priority=items.PRIORITY_SOON)
    if same:
        return {"plant": get(same["id"]), "duplicate": True}
    return {"plant": get(pid), "duplicate": False}


def _keep_photo(c, plant_id: str, jpeg: bytes) -> None:
    key = f"plants/{plant_id}.jpg"
    get_storage().put(key, io.BytesIO(jpeg), "image/jpeg")
    c.execute("UPDATE plants SET photo_key = ?, photo_at = ? WHERE id = ?", (key, now().replace(":", ""), plant_id))


def set_photo(plant_id: str, photo: bytes) -> dict:
    jpeg = photo_jpeg(photo)
    get(plant_id)
    with transaction() as c:
        _keep_photo(c, plant_id, jpeg)
    return get(plant_id)


def photo(plant_id: str) -> bytes | None:
    """The photo it was added from."""
    with connect() as c:
        r = c.execute("SELECT photo_key FROM plants WHERE id = ?", (plant_id,)).fetchone()
    if not r:
        raise NotFound(plant_id)
    return get_storage().read(r["photo_key"]) if r["photo_key"] else None


def start_library() -> None:
    """When the server starts: the stock photos cards had before the drawings go, and the AI is asked about plants it
    hasn't described yet (from before the drawings, or added while there was no AI)."""
    with connect() as c:
        stock = [r["picture_key"] for r in c.execute("SELECT picture_key FROM plants WHERE picture_key IS NOT NULL")]
    for key in stock:
        get_storage().delete(key)
    with transaction() as c:
        c.execute("UPDATE plants SET picture_key = NULL WHERE picture_key IS NOT NULL")
        looks.queue(c)


def update(plant_id: str, changes: dict) -> dict:
    """Change a plant's count, name or days between checks. A new name looks its care up again."""
    current = get(plant_id)
    renamed = ("name" in changes and changes["name"].strip() != current["name"]) or (
        "scientific" in changes and changes["scientific"].strip() != current["scientific"])
    with transaction() as c:
        if "quantity" in changes:
            c.execute("UPDATE plants SET quantity = ? WHERE id = ?", (max(1, int(changes["quantity"])), plant_id))
        if renamed:
            c.execute("UPDATE plants SET name = ?, scientific = ?, named_by = 'you', unsure = 0, candidates = '[]', "
                      "care = NULL, water_days = NULL, look = NULL WHERE id = ?",
                      (changes.get("name", current["name"]).strip(), changes.get("scientific", current["scientific"]).strip(),
                       plant_id))
            looks.queue(c)
            items.enqueue(c, "plant_care", None, {"plant_id": plant_id}, priority=items.PRIORITY_SOON)
        c.execute("UPDATE plants SET updated_at = ? WHERE id = ?", (now(), plant_id))
    if renamed and current["task_id"]:
        _rename_task(current["task_id"], current["name"], changes.get("name", current["name"]).strip())
    if renamed:
        renames.follow()
    if "water_days" in changes:
        set_interval(plant_id, int(changes["water_days"]), first=_moved(current, int(changes["water_days"])))
    return get(plant_id)


def _moved(p: dict, days: int) -> date | None:
    """When the next check comes round with the new gap: as many days sooner or later as the gap changed by."""
    if not p["next_check"] or not p["water_days"] or p["next_check"] <= date.today().isoformat():
        return None
    return max(date.fromisoformat(p["next_check"]) + timedelta(days=days - p["water_days"]), date.today())


def _rename_task(task_id: str, was: str, name: str) -> None:
    """The plant's new name on its task, leaving any other words the person gave it."""
    try:
        text = tasks.get(task_id)["text"]
        tasks.update(task_id, {"text": text.replace(was, name, 1) if was in text else _task_text(name)})
    except NotFound:
        pass


def set_interval(plant_id: str, days: int, first: date | None = None) -> None:
    """Check the plant every `days` days, through its repeating task, made or brought back if missing."""
    days = max(1, min(days, 60))
    p = get(plant_id)
    with transaction() as c:
        c.execute("UPDATE plants SET water_days = ? WHERE id = ?", (days, plant_id))
    task = None
    if p["task_id"]:
        try:
            task = tasks.get(p["task_id"])
        except NotFound:
            task = None
    if task and not task["done"]:
        changes = {"repeat": f"{days}d"}
        if first:
            changes["due"] = first.isoformat()
        tasks.update(task["id"], changes)
        return
    due = first or date.today() + timedelta(days=days)
    made = tasks.add(_task_text(p["name"]), due=due.isoformat(), list_name=LIST, repeat=f"{days}d")
    with transaction() as c:
        c.execute("UPDATE plants SET task_id = ? WHERE id = ?", (made["id"], plant_id))


def watered(plant_id: str) -> dict:
    """Checked and watered today: the task is ticked and comes back after the plant's usual gap."""
    p = get(plant_id)
    days = p["water_days"] or sources.BASIC_DAYS
    if p["task_id"] and p["next_check"]:
        tasks.update(p["task_id"], {"done": True})
    with transaction() as c:
        c.execute("UPDATE plants SET last_watered = ? WHERE id = ?", (date.today().isoformat(), plant_id))
    set_interval(plant_id, days, first=date.today() + timedelta(days=days))
    return get(plant_id)


def delete(plant_id: str) -> None:
    p = get(plant_id)
    with connect() as c:
        r = c.execute("SELECT photo_key FROM plants WHERE id = ?", (plant_id,)).fetchone()
        c.execute("DELETE FROM plants WHERE id = ?", (plant_id,))
    if p["task_id"]:
        tasks.delete(p["task_id"])
    if r and r["photo_key"]:
        get_storage().delete(r["photo_key"])


def look_up_care(plant_id: str | None, payload: dict) -> None:
    """The plant_care job: care from the best source, and the watering reminder set from it."""
    pid = payload.get("plant_id") or plant_id
    try:
        p = get(pid)
    except NotFound:
        return
    found = sources.care(p["name"], p["scientific"])
    with transaction() as c:
        c.execute("UPDATE plants SET care = ? WHERE id = ?", (json.dumps(found), pid))
    # A gap chosen by hand stays; otherwise the care's gap sets it.
    if not p["water_days"] or not p["care"]:
        set_interval(pid, found["water_days"])
