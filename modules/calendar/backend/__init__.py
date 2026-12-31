"""Calendar: Google Calendar events, dated tasks and reminders on one page, and days or evenings kept clear."""

from app import gcal
from app.modules import Module

from . import trips
from .alerts import alerts
from .routes import routes
from .spoken import spoken, typed

SCHEMA = """
CREATE TABLE IF NOT EXISTS calendar_clear (
    day TEXT NOT NULL,
    part TEXT NOT NULL CHECK (part IN ('day', 'evening')),
    created_at TEXT NOT NULL,
    PRIMARY KEY (day, part)
) WITHOUT ROWID;
"""

module = Module(name="calendar", routes=routes, schema=SCHEMA + trips.SCHEMA, tick=trips.tick, brief=trips.brief,
                records=trips.records, exports=trips.part, spoken=spoken, typed=typed, alerts=alerts, watch=gcal.watch)
