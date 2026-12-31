"""Spoken and typed commands: what was asked for, the tasks, notes and so on found in it, and making them."""

import logging
import threading

from fastapi import File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import heard, tenant, typed, voice
from ..extract import transcribe, transcription_available, warm_whisper
from ..modules import Module, Routes
from ..worker import worker
from . import common
from .common import check_sizes, read_upload

routes = Routes()


class VoiceText(BaseModel):
    text: str = Field(max_length=20_000)


class VoiceActions(BaseModel):
    actions: list[dict]


@routes.post("/api/voice/warm", status_code=204)
def voice_warm(planning: bool = True):
    """Called when the dictation box opens, so the models are loaded by the time the person stops speaking. They
    load here rather than at startup: together they hold about 2 GB, and most days no one speaks a command.
    `planning` is off for words that are only written down, which don't need the text model."""
    if planning:
        voice.warm()
    if _speech_warming.acquire(blocking=False):
        def warm() -> None:
            try:
                warm_whisper()
            finally:
                _speech_warming.release()

        threading.Thread(target=tenant.bound(warm), name="recall-warm-speech", daemon=True).start()


_speech_warming = threading.Lock()


@routes.post("/api/voice/plan")
def voice_plan(body: VoiceText):
    if not voice.available():
        raise HTTPException(400, "Spoken commands are turned off (HARBOUR_VOICE_COMMANDS).")
    return {"text": body.text, "actions": voice.plan(body.text), "question": voice.is_question(body.text), **voice.choices()}


class TypedText(BaseModel):
    text: str = Field(max_length=typed.MAX_INPUT_CHARS)
    # Whether any of it was said aloud.
    spoken: bool = False


@routes.post("/api/typed/ready", status_code=204)
def typed_ready():
    """Called when Quick add opens, so that the AI has started by the time there is something to ask."""
    typed.expect()


@routes.post("/api/typed/plan")
def typed_plan(body: TypedText):
    """What is asked for in plain words, read by the AI, to check and then save with /api/voice/apply."""
    return {"text": body.text, **typed.plan(body.text, body.spoken), **voice.choices()}


@routes.post("/api/voice/plan-audio")
def voice_plan_audio(file: UploadFile = File(...)):
    """For browsers without live speech recognition: transcribe the recording here, then plan."""
    if not voice.available():
        raise HTTPException(400, "Spoken commands are turned off (HARBOUR_VOICE_COMMANDS).")
    if not transcription_available():
        raise HTTPException(400, "Transcription is turned off, so a recording can't be read.")
    check_sizes([file])
    voice.warm()
    try:
        text = transcribe(read_upload(file), file.filename or "command.webm", names=heard.hints()).strip()
    except RuntimeError as e:
        logging.getLogger(__name__).warning("couldn't transcribe a spoken command: %s", e)
        raise HTTPException(422, "Couldn't read the recording. Try again.")
    return {"text": text, "actions": voice.plan(text), "question": voice.is_question(text), **voice.choices()}


@routes.post("/api/voice/listen")
def voice_listen(session: str = Form(..., max_length=64), start: int = Form(0, ge=0), final: bool = Form(False),
                 planning: bool = Form(True), file: UploadFile = File(...)):
    """The next piece of a recording, sent a few times a second, starting `start` bytes in. Returns what was heard,
    the actions found in the sentences finished so far, and how much of the recording the server has. The last
    piece comes with `final`, and its answer waits for the rest to be planned.
    With `planning` off the words are only written down, as for a spoken question."""
    if planning and not voice.available():
        raise HTTPException(400, "Spoken commands are turned off (HARBOUR_VOICE_COMMANDS).")
    if not transcription_available():
        raise HTTPException(400, "Transcription is turned off, so a recording can't be read.")
    if start + (file.size or 0) > common.settings.max_file_mb * 1024 * 1024:
        raise HTTPException(413, f"The recording is larger than {common.settings.max_file_mb} MB")
    if planning:
        voice.warm()
    try:
        said = voice.listen(session, read_upload(file), start, final, planning)
        return {**said, "question": voice.is_question(said["text"]), **voice.choices()} if final and planning else said
    except voice.OutOfStep:
        raise HTTPException(409, "Send the recording from the start") from None
    except voice.Busy:
        raise HTTPException(503, "Too many recordings are being listened to; try again in a moment") from None


@routes.post("/api/voice/apply", status_code=201)
def voice_apply(body: VoiceActions):
    try:
        made = voice.apply(body.actions)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    worker.wake()
    return made


module = Module(name="voice", routes=routes)
