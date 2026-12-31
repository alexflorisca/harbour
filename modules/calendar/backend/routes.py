import re
from contextlib import contextmanager
from datetime import date
from typing import Literal
from zoneinfo import available_timezones

from fastapi import HTTPException, Path, Query
from pydantic import BaseModel, Field, field_validator, model_validator

from app import gcal, mailboxes, reminders
from app.importers import gdrive
from app.modules import Routes
from app.web import DAY, NEW_ID

from . import calendar, change, event, invitation, search, trips

routes = Routes()

PART = r"^(day|evening)$"
TIME = r"^([01]\d|2[0-3]):[0-5]\d$"
Scope = Literal["this", "following", "all"]
Repeat = Literal["never", "daily", "weekdays", "weekly", "fortnightly", "monthly", "yearly"]


class EventFields(BaseModel):
    """What can be set on an event. When it is comes as one: `day`, with `at` and `minutes` or, all day, `last`."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    day: str | None = Field(default=None, pattern=DAY)
    at: str | None = Field(default=None, pattern=TIME)
    minutes: int = Field(default=60, ge=5, le=31 * 24 * 60)
    last: str | None = Field(default=None, pattern=DAY)
    zone: str | None = Field(default=None, max_length=60)
    location: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=8000)
    guests: list[str] | None = Field(default=None, max_length=event.MOST_PEOPLE)
    # Who was on the list when the person began changing it. Anyone else there now was added meanwhile, and stays.
    guests_were: list[str] | None = Field(default=None, max_length=event.MOST_PEOPLE)
    repeat: Repeat | None = None
    until: str | None = Field(default=None, pattern=DAY)
    meet: bool | None = None
    # Whether Google emails the guests about it.
    tell: bool = False

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("an event needs a name")
        return v.strip() if v else v

    @field_validator("guests")
    @classmethod
    def _guests(cls, v: list[str] | None) -> list[str] | None:
        if any(len(g) > 254 or not re.fullmatch(r"[^\s@,;<>]+@[^\s@,;<>]+", g) for g in v or []):
            raise ValueError("a guest needs an email address")
        return v

    @field_validator("zone")
    @classmethod
    def _zone(cls, v: str | None) -> str | None:
        # One this computer doesn't know gives way to the calendar's own.
        return v if v in available_timezones() else None

    @model_validator(mode="after")
    def _ends_after_it_starts(self):
        if self.day and self.last and self.last < self.day:
            raise ValueError("an event can't end before it starts")
        return self


class Source(BaseModel):
    """The email or note an event is made from."""

    title: str = Field(default="", max_length=300)
    link: str = Field(pattern=event.SOURCE)


class EventIn(EventFields):
    title: str = Field(min_length=1, max_length=200)
    day: str = Field(pattern=DAY)
    source: Source | None = None
    # The Google account to add it to, as events name it. Without one, it goes where the last event was put.
    account: str | None = Field(default=None, max_length=100)


class EventChange(EventFields):
    scope: Scope = "this"


class AnswerIn(BaseModel):
    answer: Literal["yes", "maybe", "no"]
    scope: Literal["this", "all"] = "this"


class InvitationIn(BaseModel):
    """The calendar file an email came with, and the Google account the email is in."""

    calendar: str = Field(min_length=1, max_length=invitation.MAX_TEXT)
    account: str = Field(default="", max_length=100)


class InvitationAnswerIn(InvitationIn):
    answer: Literal["yes", "maybe", "no"]
    note: str | None = Field(default=None, max_length=1000)


EVENT_ID = Query(min_length=1, max_length=1024)
LEFT_OUT = Query(min_length=1, max_length=1024)
ACCOUNT = Query(default="", max_length=100)


@contextmanager
def _google():
    """Google's refusals, in words that say what to do."""
    try:
        yield
    except change.Refused as e:
        raise HTTPException(400, str(e)) from e
    except change.Gone as e:
        raise HTTPException(404, "This event isn’t in your calendar any more.") from e
    except mailboxes.MaybeSent as e:
        raise HTTPException(502, "Your answer may not have been sent. Look in Sent before answering again.") from e
    except mailboxes.SignedOut as e:
        raise HTTPException(403, str(e)) from e
    except gdrive.DriveError as e:
        if mailboxes.name_of(e) != "Gmail":
            raise HTTPException(502, mailboxes.say(e)) from e
        raise HTTPException(*gcal.problem(e)) from e


@routes.get("/api/calendar/days")
def calendar_days(start: str = Query(pattern=DAY), days: int = Query(default=42, ge=1, le=calendar.MAX_DAYS)):
    """What is on each day from `start` (the client's date) on. Events are missing, with `error` set, when Google
    can't be reached, so tasks and reminders still show."""
    return calendar.days(date.fromisoformat(start), days)


@routes.get("/api/calendar/version")
def calendar_version():
    """Which calendar the days are of now. Asked every so often by an open page, which loads again any days that say
    another. Google isn't asked: `gcal.watch` does that."""
    return {"version": gcal.version()}


@routes.get("/api/calendar/event")
def calendar_event(id: str = EVENT_ID, account: str = ACCOUNT):
    """One event with everything it says: who is coming, its notes and its files."""
    with _google():
        found = event.booking(id) if id.startswith(reminders.BOOKING_ID) else event.details(id, account)
        if not found:
            raise change.Gone
        return found


@routes.get("/api/calendar/event/repeat")
def calendar_event_repeat(id: str = EVENT_ID, account: str = ACCOUNT):
    """How an event repeats, which Google keeps apart from each time it happens."""
    with _google():
        return change.repeat_of(id, account)


@routes.patch("/api/calendar/event")
def calendar_change_event(body: EventChange, id: str = EVENT_ID, account: str = ACCOUNT):
    """Change what was sent and nothing else: this time only, this and the ones after, or every one."""
    with _google():
        return change.edit(id, account, body.model_dump(exclude_unset=True), body.scope, body.tell)


@routes.delete("/api/calendar/event", status_code=204)
def calendar_delete_event(id: str = EVENT_ID, account: str = ACCOUNT, scope: Scope = "this", tell: bool = False):
    with _google():
        change.delete(id, account, scope, tell)


@routes.put("/api/calendar/event/answer", status_code=204)
def calendar_answer(body: AnswerIn, id: str = EVENT_ID, account: str = ACCOUNT):
    """Answer an invitation. Whoever sent it is told, as when answering in Google Calendar."""
    with _google():
        change.answer(id, account, body.answer, body.scope)


@routes.post("/api/calendar/invitation")
def calendar_invitation(body: InvitationIn):
    """The event an emailed invitation is for, as the calendar has it now, and the answer given. Null when there is
    nothing to answer."""
    with _google():
        return invitation.look(body.calendar, body.account)


@routes.put("/api/calendar/invitation/answer", status_code=204)
def calendar_answer_invitation(body: InvitationAnswerIn):
    """Answer an invitation from its email. An event that isn't in the calendar yet is added to it."""
    with _google():
        invitation.answer(body.calendar, body.account, body.answer, body.note)


@routes.get("/api/calendar/search")
def calendar_search(q: str = Query(max_length=200), limit: int = Query(default=6, ge=1, le=50)):
    """Events that say what was searched for, the next to come first and then the latest gone by."""
    return search.find(q, limit)


@routes.post("/api/calendar/events", status_code=201)
def calendar_add_event(body: EventIn):
    if not gcal.connected():
        raise HTTPException(400, "Connect Google Calendar in Settings first")
    with _google():
        return change.create(body.model_dump(exclude_unset=True), body.tell)


@routes.put("/api/calendar/clear/{day}/{part}", status_code=204)
def calendar_keep_clear(day: str = Path(pattern=DAY), part: str = Path(pattern=PART)):
    calendar.set_clear(day, part, True)


@routes.delete("/api/calendar/clear/{day}/{part}", status_code=204)
def calendar_unclear(day: str = Path(pattern=DAY), part: str = Path(pattern=PART)):
    calendar.set_clear(day, part, False)


class TripIn(BaseModel):
    id: str | None = Field(default=None, pattern=NEW_ID)
    title: str = Field(min_length=1, max_length=100)
    first: str = Field(pattern=DAY)
    last: str = Field(pattern=DAY)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("a trip needs a name")
        return v.strip()

    @model_validator(mode="after")
    def _days(self):
        _check_days(self.first, self.last)
        return self


class TripPatch(BaseModel):
    title: str | None = Field(default=None, max_length=100)
    first: str | None = Field(default=None, pattern=DAY)
    last: str | None = Field(default=None, pattern=DAY)
    # Puts back one that was taken away.
    removed: Literal[False] | None = None


def _check_days(first: str, last: str) -> None:
    if last < first:
        raise ValueError("A trip can’t end before it starts.")
    if (date.fromisoformat(last) - date.fromisoformat(first)).days >= trips.MOST_DAYS:
        raise ValueError(f"A trip can be up to {trips.MOST_DAYS} days long.")


@contextmanager
def _trip():
    try:
        yield
    except trips.Missing as e:
        raise HTTPException(404, "This trip isn’t here any more.") from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@routes.get("/api/calendar/trips")
def calendar_trips():
    """Every trip, earliest first."""
    return trips.everything()


@routes.post("/api/calendar/trips", status_code=201)
def calendar_add_trip(body: TripIn):
    return trips.add(body.title, body.first, body.last, body.id)


@routes.get("/api/calendar/trips/{trip_id}")
def calendar_trip(trip_id: str):
    """One trip: what is on each of its days, and the notes with it."""
    with _trip():
        return trips.page(trip_id)


@routes.patch("/api/calendar/trips/{trip_id}")
def calendar_edit_trip(trip_id: str, body: TripPatch):
    with _trip():
        if body.removed is False:
            trips.remove(trip_id, gone=False)
        if body.first and body.last:
            _check_days(body.first, body.last)
        return trips.edit(trip_id, (body.title or "").strip() or None, body.first, body.last)


@routes.delete("/api/calendar/trips/{trip_id}", status_code=204)
def calendar_remove_trip(trip_id: str):
    """Take a trip away. What was booked for it, and its notes, stay."""
    with _trip():
        trips.remove(trip_id)


@routes.put("/api/calendar/trips/{trip_id}/items/{item_id}", status_code=204)
def calendar_trip_add_note(trip_id: str, item_id: str):
    with _trip():
        trips.put_note(trip_id, item_id, True)


@routes.delete("/api/calendar/trips/{trip_id}/items/{item_id}", status_code=204)
def calendar_trip_take_note(trip_id: str, item_id: str):
    with _trip():
        trips.put_note(trip_id, item_id, False)


@routes.put("/api/calendar/trips/{trip_id}/left-out", status_code=204)
def calendar_trip_leave_out(trip_id: str, key: str = LEFT_OUT):
    """Leave something off the trip's page. It stays in the calendar."""
    with _trip():
        trips.leave_out(trip_id, key, True)


@routes.delete("/api/calendar/trips/{trip_id}/left-out", status_code=204)
def calendar_trip_put_back(trip_id: str, key: str = LEFT_OUT):
    with _trip():
        trips.leave_out(trip_id, key, False)
