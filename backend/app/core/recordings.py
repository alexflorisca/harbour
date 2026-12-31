"""Recordings from a phone's recorder app."""

from datetime import datetime

from fastapi import File, Form, HTTPException, UploadFile

from .. import items, recordings
from ..modules import Module, Routes
from ..worker import worker
from .common import check_sizes, upload_file

routes = Routes()


@routes.post("/api/recordings")
def add_recording(file: UploadFile = File(...), recorded_at: datetime = Form(...), older: bool = Form(False)):
    """A note for a recording made on the phone at `recorded_at`. Sending one again changes nothing: `added` is then
    false. `older` ones, from before this was turned on, are read after everything else."""
    check_sizes([file])
    name = file.filename or "Recording.m4a"
    if not items.is_media(items.guess_mime(name, file.content_type), name):
        raise HTTPException(415, "That isn't a recording.")
    item_id, added = recordings.keep(name, upload_file(file), file.content_type, recorded_at, older)
    worker.wake()
    return {"id": item_id, "added": added}


module = Module(name="recordings", routes=routes)
