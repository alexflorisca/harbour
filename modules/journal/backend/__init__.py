"""Journal: private entries, written or spoken, and the patterns in them.

Entries are not notes. They have a table of their own and the module deliberately declares no `records`, `brief` or
`previews`, so search, Ask, counts, automatic tags, Home and the tools for AI agents never come across
them. `spoken` only adds entries, and tells no one what is in them. `exports` puts them in the export its owner asks for,
which can leave them out.
"""

from app.modules import Module

from . import exported
from .routes import routes
from .spoken import spoken

SCHEMA = """
CREATE TABLE IF NOT EXISTS journal_entries (
    id TEXT PRIMARY KEY,
    day TEXT NOT NULL,
    text TEXT NOT NULL,
    written_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS journal_entries_day ON journal_entries(day, written_at);

-- Pictures and documents brought in with older notes. Kept here rather than with other files, so they are deleted and
-- backed up with the journal itself.
CREATE TABLE IF NOT EXISTS journal_files (
    id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES journal_entries(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    mime TEXT NOT NULL,
    data BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS journal_files_entry ON journal_files(entry_id);

-- The last look for patterns, as one row.
CREATE TABLE IF NOT EXISTS journal_patterns (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    looked_at TEXT NOT NULL,
    since TEXT NOT NULL,
    read INTEGER NOT NULL,
    found TEXT NOT NULL
);
"""

module = Module(name="journal", optional=True, routes=routes, schema=SCHEMA, spoken=spoken, exports=exported.part)
