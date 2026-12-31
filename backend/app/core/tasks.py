"""Tasks, and the unticked checklist items in notes listed alongside them."""

import logging

from fastapi import File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import ai, items, mentions, old_tasks, quickadd, scan_tasks, shared_lists, shopping, tasks
from ..db import connect
from ..modules import Module, Routes
from ..storage import get_storage
from ..task_needs import needs
from ..web import NEW_ID
from .common import check_sizes, read_upload

routes = Routes()

# A photo or a scan of a few pages. Anything bigger isn't a list.
MAX_LOOK_BYTES = 40 * 1024 * 1024


class TaskIn(BaseModel):
    id: str | None = Field(default=None, pattern=NEW_ID)
    text: str
    due: str | None = None
    repeat: str | None = None
    list: str | None = None
    item_id: str | None = None
    quick: bool = False
    priority: int | None = None
    parent_id: str | None = None
    time: str | None = None
    link: str | None = None
    link_title: str | None = None


class TaskPatch(BaseModel):
    text: str | None = None
    due: str | None = None
    repeat: str | None = None
    list: str | None = None
    done: bool | None = None
    due_was: str | None = None
    priority: int | None = None
    parent_id: str | None = None
    time: str | None = None
    put_off: str | None = None
    kept: bool | None = None
    waiting_until: str | None = None


class ListIn(BaseModel):
    list: str


class ShareIn(ListIn):
    email: str


class Untick(BaseModel):
    due: str | None = None


@routes.get("/api/tasks")
def list_tasks(done: bool = False, list: str | None = None):
    found = mentions.in_tasks(tasks.list_tasks(done=done, list_name=list))
    return found if done else shopping.with_aisles(found)


@routes.get("/api/tasks/lists")
def task_lists():
    return tasks.lists()


@routes.get("/api/tasks/lists/people")
def people_to_share_with(list: str):
    """Who a list can be shared with, and who it is."""
    try:
        return shared_lists.people(list)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@routes.post("/api/tasks/lists/share", status_code=204)
def share_list(body: ShareIn):
    try:
        shared_lists.share(body.list, body.email)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@routes.post("/api/tasks/lists/unshare", status_code=204)
def unshare_list(body: ShareIn):
    try:
        shared_lists.unshare(body.list, body.email)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@routes.post("/api/tasks/lists/leave", status_code=204)
def leave_list(body: ListIn):
    """Stop seeing a list someone else shared."""
    shared_lists.leave(body.list)


@routes.get("/api/tasks/old")
def old_task():
    """The one old task to ask about today: is it still wanted? Null when there is none, or it has been answered."""
    return old_tasks.to_ask_about()


@routes.post("/api/tasks/{task_id}/steps")
def steps_of_a_task(task_id: str):
    """What the AI would break a task into, for the person to check. Nothing is added."""
    try:
        return {"steps": old_tasks.steps(task_id)}
    except items.NotFound:
        raise
    except Exception as e:
        logging.getLogger(__name__).exception("couldn't break a task down")
        raise HTTPException(502, ai.explain(e)) from e


@routes.get("/api/tasks/parse")
def parse_task(text: str):
    return quickadd.parse(text, known_lists=[l["name"] for l in tasks.lists()])


@routes.post("/api/tasks/scan")
def scan_for_tasks(file: UploadFile = File(...)):
    """A photo or scan of a handwritten list: the tasks on it, for the person to check. Saved with /api/voice/apply."""
    check_sizes([file])
    data = read_upload(file)
    try:
        return scan_tasks.read(data, file.filename or "scan", file.content_type or "")
    except scan_tasks.Unreadable as e:
        raise HTTPException(422, str(e)) from e
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        logging.getLogger(__name__).exception("couldn't read a handwritten list")
        raise HTTPException(502, ai.explain(e)) from e


@routes.post("/api/items/{item_id}/things-to-do")
def things_to_do(item_id: str, scanned: bool = False):
    """Whether a page just added is a to-do list, or has things to do on it, for the person to say what becomes of
    them. An extra on top of the upload, so a page that can't be read simply has none."""
    items.get_item(item_id)
    with connect() as c:
        files = c.execute("SELECT * FROM files WHERE item_id = ? AND role = 'original'", (item_id,)).fetchall()
    if len(files) != 1 or files[0]["size"] > MAX_LOOK_BYTES:
        return scan_tasks.NOTHING
    [f] = files
    if not f["mime"].startswith("image/") and f["mime"] != "application/pdf":
        return scan_tasks.NOTHING
    try:
        return scan_tasks.look(get_storage().read(f["storage_key"]), f["filename"], f["mime"], scanned)
    except Exception:
        logging.getLogger(__name__).warning("couldn't look for things to do in %s", item_id, exc_info=True)
        return scan_tasks.NOTHING


@routes.post("/api/tasks", status_code=201)
def add_task(body: TaskIn):
    try:
        return tasks.add(body.text, body.due, body.list, body.item_id, quick=body.quick, repeat=body.repeat,
                         priority=body.priority, parent_id=body.parent_id, task_id=body.id, time=body.time,
                         link=body.link, link_title=body.link_title)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@routes.patch("/api/tasks/{task_id}")
def update_task(task_id: str, body: TaskPatch):
    try:
        return tasks.update(task_id, body.model_dump(exclude_unset=True))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@routes.get("/api/tasks/{task_id}/needs")
def task_needs(task_id: str):
    """What helps get a task done: who to ring, and the emails, files and notes that go with it."""
    return needs(tasks.get(task_id))


@routes.post("/api/tasks/{task_id}/untick")
def untick_task(task_id: str, body: Untick):
    """Undo ticking a task off. `due` is the date it had before."""
    try:
        return tasks.untick(task_id, body.due)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@routes.delete("/api/tasks/{task_id}", status_code=204)
def delete_task(task_id: str):
    tasks.delete(task_id)


@routes.post("/api/tasks/clear-done")
def clear_done_tasks():
    return {"deleted": tasks.clear_done()}


module = Module(name="tasks", routes=routes)
