"""Reminders, the calendar feed made from them, and today's Google Calendar events."""

import secrets
import sqlite3
from datetime import date, timedelta

from fastapi import HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .. import accounts, gcal, reminders, tenant
from ..importers import gdrive
from ..modules import Module, Routes
from ..web import NEW_ID
from . import common

routes = Routes()


class ReminderIn(BaseModel):
    id: str | None = Field(default=None, pattern=NEW_ID)
    due: str
    text: str


class ReminderPatch(BaseModel):
    done: bool | None = None
    due: str | None = None
    text: str | None = None


@routes.get("/api/reminders")
def list_reminders(include_done: bool = False):
    return reminders.upcoming(include_done=include_done)


@routes.post("/api/items/{item_id}/reminders", status_code=201)
def add_reminder(item_id: str, body: ReminderIn):
    try:
        return reminders.add(item_id, body.due, body.text, reminder_id=body.id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@routes.patch("/api/reminders/{reminder_id}")
def update_reminder(reminder_id: str, body: ReminderPatch):
    try:
        return reminders.update(reminder_id, body.model_dump(exclude_unset=True))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except sqlite3.IntegrityError:
        raise HTTPException(409, "this item already has that reminder on that date") from None


@routes.post("/api/reminders/{reminder_id}/calendar")
def reminder_to_calendar(reminder_id: str, account: str | None = Query(default=None, max_length=100)):
    """`account` is the Google account to add it to, as events name it. Without one, it goes where the last event was put."""
    if not gcal.connected():
        raise HTTPException(400, "Connect Google Calendar in Settings first")
    try:
        return reminders.add_to_calendar(reminder_id, common.settings.public_url.rstrip("/") + "/", account)
    except gdrive.DriveError as e:
        raise HTTPException(*gcal.problem(e)) from e


@routes.get("/api/calendar/today")
def calendar_today():
    return _calendar_on(date.today())


@routes.get("/api/calendar/tomorrow")
def calendar_tomorrow():
    return _calendar_on(date.today() + timedelta(days=1))


def _calendar_on(day: date) -> dict:
    """A day's Google Calendar events, with that day's bookings from emails that the calendar doesn't have yet. Only the
    bookings when Calendar isn't connected or can't be reached, so Home still loads."""
    version = gcal.version()
    bookings = reminders.bookings_on(day)
    if not gcal.connected():
        return {"version": version, "connected": False, "events": reminders.with_bookings([], bookings, read=False)}
    try:
        return {"version": version, "connected": True, "events": reminders.with_bookings(gcal.events(day), bookings)}
    except gdrive.DriveError as e:
        return {"version": version, "connected": True, "events": reminders.with_bookings([], bookings, read=False),
                "error": str(e).replace("Drive API", "Google Calendar")}


@routes.delete("/api/reminders/{reminder_id}", status_code=204)
def delete_reminder(reminder_id: str):
    reminders.delete(reminder_id)


@routes.get("/api/reminders/feed")
def reminder_feed_url():
    token = reminders.feed_token()
    user = tenant.current()
    who = f"u={user.id}&" if user and not user.owner else ""
    return {"url": common.settings.public_url.rstrip("/") + "/api/calendar.ics" + (f"?{who}key={token}" if token else "")}


@routes.get("/api/calendar.ics", include_in_schema=False)
def calendar_feed(key: str = "", u: str = ""):
    """Reminders as an iCalendar feed to subscribe to from a calendar app. `u` says whose; the owner's has none."""
    user = None
    if accounts.enabled():
        user = next((p for p in accounts.all_users() if (p.id == u if u else p.owner)), None)
        if user is None:
            raise HTTPException(401, "bad calendar key")
    with tenant.use(user):
        expected = reminders.feed_token()
        if expected and not secrets.compare_digest(key.encode(), expected.encode()):
            raise HTTPException(401, "bad calendar key")
        body = reminders.ics()
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'inline; filename="recall.ics"'})


module = Module(name="reminders", routes=routes)
