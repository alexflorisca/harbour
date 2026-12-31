"""The morning brief, the order the day's tasks and reminders were put in, and today for a phone's home screen."""

import json
from datetime import date

from fastapi import Query
from pydantic import BaseModel, Field

from .. import brief, glance
from ..db import kv_get, kv_set
from ..modules import Module, Routes
from ..web import DAY

routes = Routes()


@routes.get("/api/brief")
def morning_brief():
    """Today at a glance: due tasks, the week's reminders and bookings, new email, and what modules add."""
    return brief.build()


class TodayOrderIn(BaseModel):
    day: str = Field(pattern=DAY)
    keys: list[str] = Field(max_length=500)


@routes.get("/api/today-order")
def get_today_order():
    """The order the user put today's tasks and reminders in, the first three being what matters most. Kept for one
    day: the client ignores an order saved for an earlier date."""
    return json.loads(kv_get("today_order") or '{"day": null, "keys": []}')


@routes.put("/api/today-order")
def set_today_order(body: TodayOrderIn):
    kv_set("today_order", json.dumps(body.model_dump()))
    return body.model_dump()


@routes.get("/api/today")
def today_at_a_glance(day: str = Query(pattern=DAY)):
    """What the Android Today widget shows on `day`, the phone's date, and on the day after."""
    return glance.build(date.fromisoformat(day))


class TickIn(BaseModel):
    key: str = Field(pattern=r"^[tr]:[\w-]{1,64}$")
    done: bool = True
    due: str | None = Field(default=None, pattern=DAY)


@routes.post("/api/today/tick", status_code=204)
def tick_from_a_glance(body: TickIn):
    """Tick off something the widget shows, or undo that. Sending it twice does it once."""
    glance.tick(body.key, body.done, body.due)


module = Module(name="today", routes=routes)
