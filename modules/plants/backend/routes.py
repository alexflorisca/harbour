from fastapi import File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.items import NotFound
from app.modules import Routes

from . import plants, sources

routes = Routes()
MAX_PHOTO = 25 * 1024 * 1024


class PlantPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    scientific: str | None = Field(default=None, max_length=160)
    quantity: int | None = Field(default=None, ge=1, le=999)
    water_days: int | None = Field(default=None, ge=1, le=60)


class KeysIn(BaseModel):
    plantnet: str | None = Field(default=None, max_length=200)
    perenual: str | None = Field(default=None, max_length=200)


def _found(fn, *args):
    try:
        return fn(*args)
    except NotFound as e:
        raise HTTPException(404, "No such plant") from e


async def _read(photo: UploadFile) -> bytes:
    data = await photo.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        raise HTTPException(413, "That photo is too large.")
    return data


@routes.get("/api/plants")
def list_plants():
    return plants.list_all()


@routes.post("/api/plants", status_code=201)
async def add_plant(photo: UploadFile | None = File(default=None), name: str = Form(default="", max_length=120)):
    """A plant from a photo, named from it, or from a name alone. Another of a kind already kept adds one to it."""
    if photo is None and not name.strip():
        raise HTTPException(422, "Send a photo or a name.")
    data = await _read(photo) if photo else None
    try:
        # Naming it waits on Pl@ntNet or Claude, so it runs off the event loop.
        return await run_in_threadpool(plants.add, data, name)
    except plants.Unreadable as e:
        raise HTTPException(422, str(e)) from e
    except sources.Unavailable as e:
        raise HTTPException(502, str(e)) from e


@routes.patch("/api/plants/{plant_id}")
def update_plant(plant_id: str, body: PlantPatch):
    return _found(plants.update, plant_id, body.model_dump(exclude_none=True))


@routes.put("/api/plants/{plant_id}/photo")
async def replace_photo(plant_id: str, photo: UploadFile = File()):
    data = await _read(photo)
    try:
        return await run_in_threadpool(_found, plants.set_photo, plant_id, data)
    except plants.Unreadable as e:
        raise HTTPException(422, str(e)) from e


@routes.get("/api/plants/{plant_id}/photo")
def plant_photo(plant_id: str):
    data = _found(plants.photo, plant_id)
    if data is None:
        raise HTTPException(404, "No photo")
    # The address changes with the photo, so it can be kept.
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@routes.post("/api/plants/{plant_id}/watered")
def plant_watered(plant_id: str):
    return _found(plants.watered, plant_id)


@routes.post("/api/plants/{plant_id}/care", status_code=202)
def refresh_care(plant_id: str):
    """Look its care up again, as after adding a key."""
    from app import items
    from app.db import transaction

    _found(plants.get, plant_id)
    with transaction() as c:
        items.enqueue(c, "plant_care", None, {"plant_id": plant_id}, priority=items.PRIORITY_SOON)


@routes.delete("/api/plants/{plant_id}", status_code=204)
def delete_plant(plant_id: str):
    _found(plants.delete, plant_id)


@routes.get("/api/plants/keys")
def plant_keys():
    return {k: bool(sources.key(k)) for k in sources.KEYS}


@routes.put("/api/plants/keys")
def set_plant_keys(body: KeysIn):
    for k, v in body.model_dump(exclude_none=True).items():
        sources.set_key(k, v)
    return plant_keys()


