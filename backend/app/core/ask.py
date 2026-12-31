"""Questions answered from the library."""

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import ask as ask_module
from ..modules import Module, Routes

routes = Routes()


class AskIn(BaseModel):
    question: str = Field(max_length=20_000)
    history: list[dict] = []
    # Set to have it answered even if it sounds like something to add.
    answer_only: bool = False


@routes.post("/api/ask")
def ask(body: AskIn):
    """Answer a question from the user's items, streamed as server-sent events."""
    if not ask_module.mode():
        raise HTTPException(400, "Asking needs an AI (choose one in Settings → Connections) or the local model (AUTO_TITLES=local)")
    if not body.question.strip():
        raise HTTPException(400, "ask a question")
    reply = ask_module.answer_stream if body.answer_only else ask_module.reply_stream
    return StreamingResponse(reply(body.question, body.history), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


module = Module(name="ask", routes=routes)
