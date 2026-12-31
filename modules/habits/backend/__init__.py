"""Habits: small things done most days, and the days they were done."""

from app.modules import Module

from . import exported, records
from .routes import routes
from .spoken import spoken, typed

SCHEMA = """
CREATE TABLE IF NOT EXISTS habits (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    cue TEXT NOT NULL DEFAULT '',
    per_week INTEGER NOT NULL DEFAULT 7,
    time TEXT NOT NULL DEFAULT '',
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    archived_at TEXT
);

CREATE TABLE IF NOT EXISTS habit_days (
    habit_id TEXT NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    PRIMARY KEY (habit_id, day)
) WITHOUT ROWID;

-- For a habit with several times a day, the times ticked on a day not all of them are done. Once they are, the day
-- moves to habit_days, so a day is only ever in one of the two.
CREATE TABLE IF NOT EXISTS habit_parts (
    habit_id TEXT NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    time TEXT NOT NULL,
    PRIMARY KEY (habit_id, day, time)
) WITHOUT ROWID;
"""

module = Module(name="habits", optional=True, routes=routes, schema=SCHEMA,
                columns={"habits": {"time": "TEXT NOT NULL DEFAULT ''"}}, records=records.records,
                exports=exported.part, spoken=spoken, typed=typed)
