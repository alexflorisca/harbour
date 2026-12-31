"""Tidying up: where unfiled items belong, items saved more than once, and the tags Harbour gives notes itself."""

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .. import auto_tags, autofile, cached, duplicates, items
from ..modules import Module, Routes
from ..worker import worker

routes = Routes()


@routes.get("/api/items/{item_id}/suggestions")
def item_suggestions(item_id: str):
    """A notebook this item probably belongs in, judged by the items most like it."""
    items.get_item(item_id)
    return autofile.suggest(item_id)


@routes.get("/api/suggestions")
def unfiled_suggestions():
    """Items outside any notebook, with where each probably belongs."""
    return cached.until_changed("unfiled", autofile.unfiled)


@routes.get("/api/suggestions/notebooks")
def suggested_notebooks():
    """Groups of unfiled items that belong together but fit no notebook yet, each with a name to start from."""
    return cached.until_changed("new_notebooks", autofile.new_notebooks)


@routes.get("/api/duplicates")
def list_duplicates():
    """Groups of items that look like the same thing saved more than once."""
    return cached.until_changed("duplicates", duplicates.find)


class IdsIn(BaseModel):
    ids: list[str]


@routes.post("/api/duplicates/dismiss", status_code=204)
def dismiss_duplicates(body: IdsIn):
    duplicates.dismiss(body.ids)


@routes.get("/api/auto-tags")
def get_auto_tags():
    """Whether Harbour tags notes itself, the list it tags from, and how many notes it still has to read."""
    return auto_tags.status()


class AutoTagsIn(BaseModel):
    on: bool


@routes.put("/api/auto-tags")
def switch_auto_tags(body: AutoTagsIn):
    auto_tags.set_on(body.on)
    worker.wake()
    return auto_tags.status()


class AutoTagIn(BaseModel):
    name: str = Field(max_length=60)
    scope: str = Field(default="", max_length=300)


@routes.post("/api/auto-tags", status_code=201)
def add_auto_tag(body: AutoTagIn):
    try:
        auto_tags.add(body.name, body.scope)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    worker.wake()
    return auto_tags.status()


@routes.delete("/api/auto-tags/{tag_id}")
def remove_auto_tag(tag_id: str):
    auto_tags.remove(tag_id)
    return auto_tags.status()


@routes.delete("/api/items/{item_id}/auto-tags", status_code=204)
def take_off_auto_tag(item_id: str, name: str):
    auto_tags.take_off(item_id, name)


module = Module(name="organise", routes=routes)
