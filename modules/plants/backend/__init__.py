"""Plants: the plants at home, each with a drawing, how many there are, its care and a reminder to check and water it."""

from app.modules import Module

from . import exported, looks, plants, records, sources
from .routes import routes
from .spoken import spoken, typed

SCHEMA = """
CREATE TABLE IF NOT EXISTS plants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    scientific TEXT NOT NULL DEFAULT '',
    quantity INTEGER NOT NULL DEFAULT 1,
    photo_key TEXT,
    photo_at TEXT,
    -- Who named it: plantnet, claude or you. Unsure when the best guess was a weak one.
    named_by TEXT,
    unsure INTEGER NOT NULL DEFAULT 0,
    -- The other likely plants for its photo, as JSON, offered when the name looks wrong.
    candidates TEXT NOT NULL DEFAULT '[]',
    -- Care as JSON (see sources.care), null while it is being looked up.
    care TEXT,
    water_days INTEGER,
    last_watered TEXT,
    -- The repeating task on the Plants list that says when to check it.
    task_id TEXT,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


module = Module(
    name="plants",
    optional=True,
    routes=routes,
    schema=SCHEMA,
    # look: what its drawing shows, as JSON (see looks), null until the AI has described it. picture_key: the stock photo
    # cards had before the drawings, cleared away when the server starts.
    columns={"plants": {"look": "TEXT", "picture_key": "TEXT"}},
    jobs={"plant_care": plants.look_up_care, looks.JOB: looks.job},
    start_library=plants.start_library,
    forget_secrets=sources.forget_keys,
    records=records.records,
    exports=exported.part,
    task_names=plants.task_names,
    names=plants.names,
    spoken=spoken,
    typed=typed,
    capabilities=lambda: {"plants_naming": bool(sources.key("plantnet")), "plants_care": bool(sources.key("perenual"))},
)
