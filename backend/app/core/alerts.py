"""What a phone asks for to alert its owner at the right times, and the Done button on an alert."""

from fastapi import Query
from pydantic import BaseModel

from .. import alerts
from ..modules import Module, Routes

routes = Routes()


@routes.get("/api/alerts")
def upcoming_alerts(morning: str = Query(default="08:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$"), skip: str = ""):
    """`morning` is when this phone wants the day's summary, and `skip` the kinds it leaves out, joined by commas."""
    return {"alerts": alerts.upcoming(morning, frozenset(skip.split(",")) - {""})}


class Done(BaseModel):
    task: str
    due: str | None = None


@routes.post("/api/alerts/done")
def done_from_alert(body: Done):
    return {"done": alerts.done(body.task, body.due)}


module = Module(name="alerts", routes=routes)
