"""Notebooks and their photos, tags, and saved searches."""

import sqlite3

from fastapi import File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from .. import items, notebook_covers
from ..db import connect, new_id, now, transaction
from ..modules import Module, Routes
from ..storage import get_storage

routes = Routes()


class NotebookIn(BaseModel):
    name: str = Field(max_length=200)

    @field_validator("name")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("a name can't be empty")
        return v.strip()


class SavedSearchIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    query: str = Field(min_length=1, max_length=500)


@routes.get("/api/searches")
def list_saved_searches():
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT id, name, query FROM saved_searches ORDER BY name COLLATE NOCASE")]


@routes.post("/api/searches", status_code=201)
def save_search(body: SavedSearchIn):
    row = {"id": new_id(), "name": body.name.strip(), "query": body.query.strip()}
    with transaction() as c:
        c.execute("INSERT INTO saved_searches (id, name, query, created_at) VALUES (?, ?, ?, ?)",
                  (row["id"], row["name"], row["query"], now()))
    return row


@routes.delete("/api/searches/{search_id}", status_code=204)
def delete_saved_search(search_id: str):
    with connect() as c:
        c.execute("DELETE FROM saved_searches WHERE id = ?", (search_id,))


@routes.get("/api/notebooks")
def list_notebooks():
    return items.list_notebooks()


@routes.post("/api/notebooks", status_code=201)
def create_notebook(body: NotebookIn):
    with transaction() as c:
        nb_id = items.ensure_notebook(c, body.name)
    return {"id": nb_id, "name": body.name.strip()}


@routes.patch("/api/notebooks/{nb_id}")
def rename_notebook(nb_id: str, body: NotebookIn):
    try:
        with transaction() as c:
            if not c.execute("UPDATE notebooks SET name = ? WHERE id = ?", (body.name, nb_id)).rowcount:
                raise items.NotFound(nb_id)
            notebook_covers.renamed(c, nb_id)
            affected = [r["id"] for r in c.execute("SELECT id FROM items WHERE notebook_id = ?", (nb_id,))]
    except sqlite3.IntegrityError:
        raise HTTPException(409, f"there is already a notebook called {body.name}") from None
    _reindex_batches(affected)
    return {"id": nb_id, "name": body.name}


def _reindex_batches(item_ids: list[str]) -> None:
    """Reindex items whose notebook or tag changed, a batch per transaction so a big one doesn't hold the
    write lock long enough for autosaves to time out."""
    for start in range(0, len(item_ids), 200):
        with transaction() as c:
            for item_id in item_ids[start:start + 200]:
                items.reindex(c, item_id)


@routes.delete("/api/notebooks/{nb_id}", status_code=204)
def delete_notebook(nb_id: str):
    """The notebook goes, and its notes go to the Trash, where they can be restored (in no notebook). Drive files and
    emails kept in it only leave it: they are the person's in Google, and deleting a notebook says nothing of them."""
    with transaction() as c:
        affected = [r["id"] for r in c.execute("SELECT id FROM items WHERE notebook_id = ?", (nb_id,))]
        c.execute("""UPDATE items SET trashed_at = ? WHERE notebook_id = ? AND trashed_at IS NULL
                     AND source NOT IN ('drive', 'gmail')""", (now(), nb_id))
        cover = items.drop_notebook(c, nb_id)
    if cover:
        get_storage().delete(cover)
    _reindex_batches(affected)


class CoverIn(BaseModel):
    drawing: str = Field(min_length=1, max_length=40)


MAX_COVER = 25 * 1024 * 1024


def _cover_call(fn, *args):
    try:
        return fn(*args)
    except items.NotFound as e:
        raise HTTPException(404, "No such notebook") from e
    except notebook_covers.Unreadable as e:
        raise HTTPException(422, str(e)) from e


@routes.get("/api/notebooks/{nb_id}/cover")
def notebook_cover(nb_id: str):
    data = _cover_call(notebook_covers.photo, nb_id)
    if data is None:
        raise HTTPException(404, "No photo")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@routes.put("/api/notebooks/{nb_id}/cover", status_code=204)
def choose_notebook_cover(nb_id: str, body: CoverIn):
    """One of the drawings, chosen by hand."""
    _cover_call(notebook_covers.set_drawing, nb_id, body.drawing)


@routes.post("/api/notebooks/{nb_id}/cover", status_code=204)
async def upload_notebook_cover(nb_id: str, photo: UploadFile = File()):
    data = await photo.read(MAX_COVER + 1)
    if len(data) > MAX_COVER:
        raise HTTPException(413, "That photo is too large.")
    await run_in_threadpool(_cover_call, notebook_covers.set_photo, nb_id, data)


@routes.delete("/api/notebooks/{nb_id}/cover", status_code=204)
def remove_notebook_cover(nb_id: str):
    _cover_call(notebook_covers.clear, nb_id)


@routes.get("/api/tags")
def list_tags():
    return items.list_tags()


@routes.patch("/api/tags/{tag_id}")
def rename_tag(tag_id: str, body: NotebookIn):
    try:
        with transaction() as c:
            if not c.execute("UPDATE tags SET name = ? WHERE id = ?", (body.name, tag_id)).rowcount:
                raise items.NotFound(tag_id)
            affected = [r["item_id"] for r in c.execute("SELECT item_id FROM item_tags WHERE tag_id = ?", (tag_id,))]
    except sqlite3.IntegrityError:
        raise HTTPException(409, f"there is already a tag called {body.name}") from None
    _reindex_batches(affected)
    return {"id": tag_id, "name": body.name}


@routes.delete("/api/tags/{tag_id}", status_code=204)
def delete_tag(tag_id: str):
    with transaction() as c:
        affected = [r["item_id"] for r in c.execute("SELECT item_id FROM item_tags WHERE tag_id = ?", (tag_id,))]
        # One Harbour gives by itself goes from its list too, or the tag would still be there.
        c.execute("DELETE FROM auto_tags WHERE id = ? OR name = (SELECT name FROM tags WHERE id = ?)", (tag_id, tag_id))
        c.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
    _reindex_batches(affected)


module = Module(name="notebooks", routes=routes)
