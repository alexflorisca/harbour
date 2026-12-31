"""Saying that two things Harbour put together don't belong together."""

from pydantic import BaseModel, Field

from .. import unrelated
from ..modules import Module, Routes

routes = Routes()


class Pair(BaseModel):
    a: str = Field(pattern=unrelated.KEY)
    b: str = Field(pattern=unrelated.KEY)


@routes.post("/api/unrelated", status_code=204)
def not_related(pair: Pair):
    """Never show these two with each other again."""
    unrelated.say(pair.a, pair.b)


@routes.post("/api/unrelated/undo", status_code=204)
def related_after_all(pair: Pair):
    unrelated.take_back(pair.a, pair.b)


module = Module(name="unrelated", routes=routes)
