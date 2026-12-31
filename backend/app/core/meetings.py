"""Meetings: today's meetings from the calendar, to offer recording them, and turning a recording into notes."""

from datetime import datetime

from fastapi import File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from .. import gcal, items, meetings
from ..extract import transcription_available
from ..importers import gdrive
from ..modules import Module, Routes
from .common import check_sizes, upload_file

routes = Routes()
OFF = "Transcription is turned off on this server (HARBOUR_TRANSCRIPTION), so a meeting can't be written up."


@routes.get("/api/meetings/today")
def meetings_today(days: int = Query(default=1, ge=1, le=7)):
    """Meetings that haven't ended, from today for `days` days: events with other people or a call to join.
    `recorded` says whether one has been recorded, and `planned` whether it is to be when it starts."""
    if not gcal.connected():
        return {"meetings": []}
    try:
        events = gcal.events(days=days)
    except gdrive.DriveError:
        return {"meetings": []}
    now = datetime.now().astimezone()
    found = []
    for e in events:
        if not e.get("meeting"):
            continue
        try:
            if datetime.fromisoformat(e["end"]).astimezone() <= now:
                continue
        except (KeyError, ValueError):
            continue
        found.append(e)
    done = meetings.recorded_for([meetings._ref(e) for e in found])
    plans = meetings.planned()
    return {"meetings": [{**e, "recorded": meetings._ref(e) in done, "planned": e["id"] in plans} for e in found]}


@routes.get("/api/meetings/planned")
def meetings_planned():
    """The ids of the events to transcribe when they start."""
    return {"events": meetings.planned()}


class PlanIn(BaseModel):
    event_id: str = Field(min_length=1, max_length=1100)
    on: bool


@routes.put("/api/meetings/planned")
def plan_meeting(body: PlanIn):
    if body.on and not transcription_available():
        raise HTTPException(400, OFF)
    meetings.plan(body.event_id, body.on)
    return meetings_planned()


class MeetingIn(BaseModel):
    title: str = ""
    event: dict | None = None
    notebook_id: str | None = None
    by_itself: bool = False


@routes.post("/api/meetings", status_code=201)
def new_meeting(body: MeetingIn):
    """A note for a meeting, to write in while it's recorded. `event` is the calendar event when the meeting is in
    the calendar, as /api/meetings/today gives it."""
    if not transcription_available():
        raise HTTPException(400, OFF)
    try:
        return items.get_item(meetings.start(title=body.title, event=body.event, notebook_id=body.notebook_id or None,
                                             by_itself=body.by_itself))
    except meetings.AlreadyBegun:
        raise HTTPException(409, "Another device is already recording this meeting.") from None


@routes.post("/api/meetings/{item_id}/call")
def meeting_call(item_id: str, file: UploadFile = File(...)):
    """The call's sound, recorded apart from the microphone (by the Mac app). Sent before the recording, which it's
    joined to as the right channel when the meeting is written up."""
    check_sizes([file])
    try:
        meetings.add_call(item_id, file.filename or "Call.m4a", upload_file(file), file.content_type)
    except items.NotFound:
        raise HTTPException(404, "That note is gone. The call's sound wasn't saved.") from None
    return {"ok": True}


@routes.post("/api/meetings/{item_id}/recording")
def meeting_recording(item_id: str, file: UploadFile = File(...), call_offset: float = Form(0.0)):
    """The meeting's recording: the note gets the conversation, speaker by speaker, with a summary on top.
    `call_offset` is how many seconds after the recording started the call's sound did, when it was sent apart."""
    check_sizes([file])
    try:
        meetings.add_recording(item_id, file.filename or "Meeting.webm", upload_file(file), file.content_type,
                               call_offset=call_offset)
    except items.NotFound:
        raise HTTPException(404, "That note is gone. The recording wasn't saved.") from None
    return items.get_item(item_id)


class DealtWith(BaseModel):
    keys: list[str] = Field(max_length=500)


@routes.get("/api/meetings/{item_id}/to-do")
def meeting_to_do(item_id: str):
    """The action items in the note still to be made into tasks or events. Nothing is added until the person says so."""
    return {"actions": meetings.to_do(item_id)}


@routes.post("/api/meetings/{item_id}/to-do/dealt-with", status_code=204)
def meeting_dealt_with(item_id: str, body: DealtWith):
    items.get_item(item_id)
    meetings.dealt_with(item_id, body.keys)


module = Module(name="meetings", routes=routes)
