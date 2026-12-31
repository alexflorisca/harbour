"""Keys for the person's own small apps, made and ended in Settings."""

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .. import app_keys, ask, modules, tenant
from ..modules import Module, Routes

routes = Routes()


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@routes.get("/api/keys")
def list_keys():
    return app_keys.all_of(tenant.current())


@routes.get("/api/keys/about")
def about_this_harbour():
    """What an app needs to know to show only what is in use here. Asking for it also tells whether its key works."""
    return {"modules_off": modules.off(), "ask": bool(ask.mode())}


@routes.post("/api/keys", status_code=201)
def make_key(body: KeyIn):
    """The key itself is in this answer and nowhere else."""
    try:
        return {"key": app_keys.make(tenant.current(), body.name.strip() or "App")}
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


@routes.delete("/api/keys/{key_id}", status_code=204)
def end_key(key_id: str):
    app_keys.end(tenant.current(), key_id)


module = Module(name="app_keys", routes=routes)
