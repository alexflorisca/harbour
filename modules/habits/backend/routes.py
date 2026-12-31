from typing import Annotated, Literal

from fastapi import HTTPException, Path, Query
from pydantic import AfterValidator, BaseModel, Field

from app.modules import Routes
from app.web import DAY

from . import habits

routes = Routes()


def _times(value: str) -> str:
    """"any", or one or more times of day, kept in the day's order: "morning,evening"."""
    times = habits.times_of(value)
    if value != "any" and (not times or len(times) != len(value.split(","))):
        raise ValueError("Choose from morning, afternoon and evening, or any")
    return ",".join(times) or "any"


Time = Annotated[str, AfterValidator(_times)]
Part = Literal["", "morning", "afternoon", "evening"]


class HabitIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    cue: str = Field(default="", max_length=120)
    per_week: int = Field(default=7, ge=1, le=7)
    time: Literal[""] | Time = ""


class HabitPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    cue: str | None = Field(default=None, max_length=120)
    per_week: int | None = Field(default=None, ge=1, le=7)
    time: Literal[""] | Time | None = None
    archived: bool | None = None


@routes.get("/api/habits")
def list_habits(since: str = Query(pattern=DAY)):
    """Habits being kept, with the days each was done from `since` (the client's date, so its time zone) on."""
    return habits.list_all(since)


@routes.post("/api/habits", status_code=201)
def create_habit(body: HabitIn):
    return habits.create(body.name.strip(), body.cue.strip(), body.per_week, body.time)


@routes.patch("/api/habits/{habit_id}")
def update_habit(habit_id: str, body: HabitPatch):
    if not habits.update(habit_id, body.model_dump(exclude_none=True)):
        raise HTTPException(404, "No such habit")
    return habits.get(habit_id)


@routes.delete("/api/habits/{habit_id}", status_code=204)
def delete_habit(habit_id: str):
    if not habits.delete(habit_id):
        raise HTTPException(404, "No such habit")


@routes.put("/api/habits/{habit_id}/days/{day}", status_code=204)
def habit_done(habit_id: str, day: str = Path(pattern=DAY), time: Part = ""):
    if not habits.set_day(habit_id, day, True, time):
        raise HTTPException(404, "No such habit")


@routes.delete("/api/habits/{habit_id}/days/{day}", status_code=204)
def habit_undone(habit_id: str, day: str = Path(pattern=DAY), time: Part = ""):
    if not habits.set_day(habit_id, day, False, time):
        raise HTTPException(404, "No such habit")
