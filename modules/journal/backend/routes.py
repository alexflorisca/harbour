from typing import Annotated

from fastapi import HTTPException, Query, Response
from pydantic import AfterValidator, AwareDatetime, BaseModel, Field

from app import ai
from app.modules import Routes
from app.web import DAY, NEW_ID, file_headers

from . import entries, patterns

routes = Routes()

LONGEST = 100_000


def _written(text: str) -> str:
    if not text.strip():
        raise ValueError("Write something first")
    return text.strip()


Text = Annotated[str, Field(max_length=LONGEST), AfterValidator(_written)]
Day = Annotated[str, Field(pattern=DAY)]


class EntryIn(BaseModel):
    id: str = Field(pattern=NEW_ID)
    day: Day
    text: Text
    written_at: AwareDatetime


class EntryPatch(BaseModel):
    day: Day | None = None
    # Empty is fine for an entry that is only pictures.
    text: str | None = Field(default=None, max_length=LONGEST)
    # The text the edit began from, to notice that the entry was changed elsewhere since.
    was: str | None = Field(default=None, max_length=LONGEST)


@routes.get("/api/journal")
def list_entries(limit: int = Query(default=50, ge=1, le=10_000), q: str = Query(default="", max_length=200)):
    """The latest entries, or with `q` the latest that say it. Only the journal's own page asks."""
    return entries.recent(limit, q)


# Changes answer with nothing: answers are kept for a month (see app/once.py), and a deleted entry should be gone.
@routes.post("/api/journal", status_code=204)
def add_entry(body: EntryIn):
    entries.add(body.id, body.day, body.text, body.written_at)


@routes.patch("/api/journal/{entry_id}", status_code=204)
def change_entry(entry_id: str, body: EntryPatch):
    changes = body.model_dump(exclude_none=True, exclude={"was"})
    if "text" in changes:
        changes["text"] = changes["text"].strip()
        if not changes["text"] and not entries.has_files(entry_id):
            raise HTTPException(422, "Write something first")
    if not entries.change(entry_id, changes, body.was):
        raise HTTPException(404, "No such entry")


@routes.delete("/api/journal/{entry_id}", status_code=204)
def delete_entry(entry_id: str):
    if not entries.delete(entry_id):
        raise HTTPException(404, "No such entry")


@routes.get("/api/journal/files/{file_id}")
def entry_file(file_id: str):
    f = entries.file(file_id)
    if not f:
        raise HTTPException(404, "No such file")
    media_type, headers = file_headers(f["filename"], f["mime"], download=False)
    # Not left in the browser's cache, as other files are: these are private.
    return Response(f["data"], media_type=media_type, headers={**headers, "Cache-Control": "no-store"})


@routes.get("/api/journal/patterns")
def last_patterns():
    return patterns.last()


@routes.post("/api/journal/patterns")
def look_for_patterns():
    """Reads the entries with the AI chosen in Settings. It finishes even if the app is closed meanwhile."""
    if not ai.available():
        raise HTTPException(400, "Finding patterns needs an AI. Choose one in Settings.")
    try:
        patterns.look()
    except patterns.Busy:
        raise HTTPException(409, "Already looking for patterns") from None
    except patterns.TooFew:
        raise HTTPException(400, f"Patterns need at least {patterns.FEWEST_ENTRIES} entries") from None
    except patterns.NoAnswer:
        raise HTTPException(502, f"{ai.name()} didn’t give an answer. Try again.") from None
    except Exception as e:
        raise HTTPException(502, ai.explain(e)) from e
    return patterns.last()
