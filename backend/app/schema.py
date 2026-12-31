"""The tables every library has. Modules add their own (see app.modules)."""

import sqlite3

# Each row's rowid is its item's rowid.
FTS_FIELDS = "item_id UNINDEXED, title, body, extracted, summary, tags, tokenize = 'porter unicode61 remove_diacritics 2'"
# The keyword index keeps no copy of the text it indexes, which would repeat every item's text (a fifth of the
# database). Older SQLite can't delete from such an index, so there it keeps the copy.
CONTENTLESS = sqlite3.sqlite_version_info >= (3, 47, 0)
FTS_COLUMNS = FTS_FIELDS + (", content = '', contentless_delete = 1, contentless_unindexed = 1" if CONTENTLESS else "")

SCHEMA = """
CREATE TABLE IF NOT EXISTS notebooks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('note', 'document', 'audio')),
    title TEXT NOT NULL DEFAULT '',
    title_is_auto INTEGER NOT NULL DEFAULT 0,
    body_html TEXT NOT NULL DEFAULT '',
    body_text TEXT NOT NULL DEFAULT '',
    extracted_text TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    notebook_id TEXT REFERENCES notebooks(id) ON DELETE SET NULL,
    source TEXT NOT NULL DEFAULT 'manual',
    source_ref TEXT,
    status TEXT NOT NULL DEFAULT 'ready',
    error TEXT,
    pinned INTEGER NOT NULL DEFAULT 0,
    organised INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    trashed_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS items_source_ref ON items(source, source_ref) WHERE source_ref IS NOT NULL;
CREATE INDEX IF NOT EXISTS items_updated ON items(updated_at DESC);
CREATE INDEX IF NOT EXISTS items_notebook ON items(notebook_id, trashed_at);
CREATE INDEX IF NOT EXISTS items_counts ON items(trashed_at, source, kind, pinned);
-- Checking an item is live from its row means reading past its whole text, as trashed_at comes after it.
CREATE INDEX IF NOT EXISTS items_live ON items(id, trashed_at);
CREATE INDEX IF NOT EXISTS items_unfiled ON items(created_at)
    WHERE notebook_id IS NULL AND trashed_at IS NULL AND source NOT IN ('drive', 'gmail');
-- The person's own live items, without reading their rows: filing suggestions look up every one's notebook.
CREATE INDEX IF NOT EXISTS items_own ON items(id, notebook_id)
    WHERE trashed_at IS NULL AND source NOT IN ('drive', 'gmail');
-- Pinned items, which the sidebar lists on every page: without it that reads every item to find none pinned.
CREATE INDEX IF NOT EXISTS items_pinned ON items(updated_at DESC) WHERE pinned = 1 AND trashed_at IS NULL;
-- The library list in its default order, which would otherwise sort every item to show the first fifty.
CREATE INDEX IF NOT EXISTS items_recent ON items(pinned DESC, updated_at DESC)
    WHERE trashed_at IS NULL AND source NOT IN ('drive', 'gmail');
-- Finding the note or file a task names after an @, which would otherwise read every title.
CREATE INDEX IF NOT EXISTS items_title ON items(title COLLATE NOCASE) WHERE trashed_at IS NULL AND source != 'gmail';

CREATE TABLE IF NOT EXISTS files (
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    role TEXT NOT NULL DEFAULT 'original' CHECK (role IN ('original', 'searchable')),
    storage_key TEXT NOT NULL,
    filename TEXT NOT NULL,
    mime TEXT NOT NULL,
    size INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    processed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS files_item ON files(item_id);

CREATE TABLE IF NOT EXISTS tags (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);

CREATE TABLE IF NOT EXISTS item_tags (
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    tag_id TEXT NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (item_id, tag_id)
);
-- Counting each tag's items, and renaming or deleting a tag, which SQLite otherwise builds an index for each time.
CREATE INDEX IF NOT EXISTS item_tags_tag ON item_tags(tag_id, item_id);

CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(""" + FTS_COLUMNS + """);

-- The distinct words of each item's indexed text, zlib-compressed, so the spelling vocabulary can drop an item's
-- old words when it changes. Keyed by id, which a VACUUM can't renumber.
CREATE TABLE IF NOT EXISTS item_words (
    item_id TEXT PRIMARY KEY,
    words BLOB NOT NULL
) WITHOUT ROWID;

-- What was brought in from other apps, so an import can say how it went and be undone.
CREATE TABLE IF NOT EXISTS imports (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    finished_at TEXT,
    undone_at TEXT,
    -- How many files or notes there are to go through, once known.
    total INTEGER,
    skipped INTEGER NOT NULL DEFAULT 0,
    -- What can't come in, as JSON: {reason: how many}.
    left_out TEXT NOT NULL DEFAULT '{}',
    -- The ids of the notebooks it made, as JSON.
    notebooks TEXT NOT NULL DEFAULT '[]',
    error TEXT
);
CREATE TABLE IF NOT EXISTS import_items (
    item_id TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
    import_id TEXT NOT NULL REFERENCES imports(id) ON DELETE CASCADE
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS import_items_import ON import_items(import_id);

-- What an import of Harbour's own export brought back besides notes, and what it said then.
CREATE TABLE IF NOT EXISTS import_rows (
    import_id TEXT NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
    tbl TEXT NOT NULL,
    key TEXT NOT NULL,
    called TEXT NOT NULL DEFAULT '',
    digest TEXT,
    PRIMARY KEY (tbl, key)
);
CREATE INDEX IF NOT EXISTS import_rows_import ON import_rows(import_id);

-- Emails and Drive files the library an export came from had, which aren't here yet. When Google brings one it gets the
-- id it had there, so everything that names it fits again. marks: what the person had set on it, as JSON.
CREATE TABLE IF NOT EXISTS expected_items (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    marks TEXT NOT NULL DEFAULT '{}',
    import_id TEXT,
    UNIQUE (source, source_ref)
) WITHOUT ROWID;
-- What waits for one of those (portable.py): a row for `tbl`, or with `col` the row of it that is to lead there.
CREATE TABLE IF NOT EXISTS waiting_rows (
    item_id TEXT NOT NULL,
    tbl TEXT NOT NULL,
    col TEXT NOT NULL DEFAULT '',
    row TEXT NOT NULL,
    import_id TEXT,
    PRIMARY KEY (item_id, tbl, col, row)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    item_id TEXT,
    payload TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status, id);
-- Looking up an item's own jobs, which would otherwise scan every waiting job.
CREATE INDEX IF NOT EXISTS jobs_item ON jobs(item_id, type, status);

-- Mirror of Google Drive metadata. Files that aren't folders get a linked item so search covers them.
CREATE TABLE IF NOT EXISTS drive_files (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    mime TEXT NOT NULL,
    parent_id TEXT,
    is_folder INTEGER NOT NULL DEFAULT 0,
    size INTEGER,
    created_time TEXT,
    modified_time TEXT,
    web_link TEXT,
    item_id TEXT REFERENCES items(id) ON DELETE SET NULL,
    text_state TEXT NOT NULL DEFAULT 'none',
    text_modified TEXT
);
CREATE INDEX IF NOT EXISTS drive_files_parent ON drive_files(parent_id);
CREATE INDEX IF NOT EXISTS drive_files_item ON drive_files(item_id);

-- Emails indexed for search, from any connected mailbox. Each gets a linked item, always with the source 'gmail': the name
-- is from when Gmail was the only one ('email' is taken, by notes made from emails). The mail itself stays where it is.
CREATE TABLE IF NOT EXISTS gmail_messages (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    item_id TEXT REFERENCES items(id) ON DELETE SET NULL,
    sender TEXT NOT NULL DEFAULT '',
    sent_at TEXT
);
CREATE INDEX IF NOT EXISTS gmail_messages_item ON gmail_messages(item_id);

-- What a mailbox other than Gmail calls a message or conversation, by the shorter id Harbour gives it (mailboxes).
CREATE TABLE IF NOT EXISTS mail_ids (
    id TEXT PRIMARY KEY,
    theirs TEXT NOT NULL,
    account TEXT NOT NULL
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS mail_ids_account ON mail_ids(account);

-- Where each email of an IMAP mailbox is: a copy of what its folders list, which IMAP can't be asked across. An email's
-- number (uid) belongs to its folder and means nothing once the folder's validity changes. `n` only ever goes up, so what
-- came after a certain row is new. `ref` is a hash of the email's Message-ID.
CREATE TABLE IF NOT EXISTS mail_places (
    n INTEGER PRIMARY KEY AUTOINCREMENT,
    account TEXT NOT NULL,
    folder TEXT NOT NULL,
    validity INTEGER NOT NULL,
    uid INTEGER NOT NULL,
    id TEXT NOT NULL,
    thread TEXT NOT NULL,
    ref TEXT NOT NULL DEFAULT '',
    at INTEGER NOT NULL,
    seen INTEGER NOT NULL DEFAULT 0,
    starred INTEGER NOT NULL DEFAULT 0,
    draft INTEGER NOT NULL DEFAULT 0,
    deleted INTEGER NOT NULL DEFAULT 0,
    files INTEGER NOT NULL DEFAULT 0,
    mine INTEGER NOT NULL DEFAULT 0,
    sender TEXT NOT NULL DEFAULT '',
    people TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    UNIQUE (account, folder, validity, uid)
);
CREATE INDEX IF NOT EXISTS mail_places_id ON mail_places(id);
CREATE INDEX IF NOT EXISTS mail_places_thread ON mail_places(thread);
CREATE INDEX IF NOT EXISTS mail_places_at ON mail_places(account, folder, at);
CREATE INDEX IF NOT EXISTS mail_places_ref ON mail_places(account, ref);

-- How each of those folders stood when it was last read, to tell whether anything has happened in it. `whole` once all of
-- it has been read.
CREATE TABLE IF NOT EXISTS mail_folders (
    account TEXT NOT NULL,
    folder TEXT NOT NULL,
    validity INTEGER NOT NULL,
    next INTEGER NOT NULL DEFAULT 0,
    many INTEGER NOT NULL DEFAULT 0,
    changed INTEGER NOT NULL DEFAULT 0,
    whole INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account, folder)
) WITHOUT ROWID;

-- Which conversation each email belongs to, by its Message-ID (hashed), emails that others mention included. A
-- conversation that turned out to be part of another is kept as "=" and its id.
CREATE TABLE IF NOT EXISTS mail_refs (
    account TEXT NOT NULL,
    ref TEXT NOT NULL,
    thread TEXT NOT NULL,
    PRIMARY KEY (account, ref)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS mail_refs_thread ON mail_refs(thread);

-- Who each email was from and to, by address.
CREATE TABLE IF NOT EXISTS gmail_addresses (
    message_id TEXT NOT NULL REFERENCES gmail_messages(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    address TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (message_id, role, address)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS gmail_addresses_address ON gmail_addresses(address);
-- People the user exchanges mail with, counted from gmail_addresses by contacts.rebuild_from_mail.
CREATE TABLE IF NOT EXISTS correspondents (
    address TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    sent INTEGER NOT NULL DEFAULT 0,
    received INTEGER NOT NULL DEFAULT 0,
    last_at TEXT NOT NULL DEFAULT '',
    automated INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;
-- The user's Google contacts ('google'), the ones Google saved from their mail ('other'), those on their phones
-- ('phone', see phone_contacts.py) and people added in Harbour ('own'), who are saved
-- to Google too where it's allowed ('own_deleted' until they're deleted there).
CREATE TABLE IF NOT EXISTS contacts (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    given TEXT NOT NULL DEFAULT '',
    family TEXT NOT NULL DEFAULT '',
    nicknames TEXT NOT NULL DEFAULT '',
    org TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    phones TEXT NOT NULL DEFAULT '',
    emails TEXT NOT NULL DEFAULT '',
    photo TEXT
);

-- An email's attachments and the text read from them. The files themselves stay in Gmail.
CREATE TABLE IF NOT EXISTS gmail_attachments (
    message_id TEXT NOT NULL REFERENCES gmail_messages(id) ON DELETE CASCADE,
    part_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    mime TEXT NOT NULL DEFAULT '',
    size INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',  -- pending, done, skipped, failed
    reason TEXT,
    text TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (message_id, part_id)
);
CREATE INDEX IF NOT EXISTS gmail_attachments_status ON gmail_attachments(status);
CREATE INDEX IF NOT EXISTS gmail_messages_sent ON gmail_messages(sent_at);

-- Copies of local files in the user's Drive backup folder.
CREATE TABLE IF NOT EXISTS backups (
    file_id TEXT PRIMARY KEY,
    drive_id TEXT NOT NULL,
    uploaded_at TEXT NOT NULL,
    missing_since TEXT
);

-- Embedded chunks of each item's text, for meaning-based search. Stored packed: see embeddings.pack and pack_text.
CREATE TABLE IF NOT EXISTS chunks (
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    idx INTEGER NOT NULL,
    text TEXT NOT NULL,
    vec BLOB NOT NULL,
    PRIMARY KEY (item_id, idx)
);

-- Hash of the text and model each item was last embedded from, so unchanged items are skipped.
CREATE TABLE IF NOT EXISTS embed_state (
    item_id TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
    hash TEXT NOT NULL
);

-- Earlier versions of each note's title and body, so an edit (or an automatic change) can be undone.
CREATE TABLE IF NOT EXISTS revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    body_html TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS revisions_item ON revisions(item_id, id DESC);

-- People, organisations, places and things items are about, found by the local model.
CREATE TABLE IF NOT EXISTS entities (
    id TEXT PRIMARY KEY,
    -- Not unique: two people can share a name.
    key TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    hidden INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS item_entities (
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    entity_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
    PRIMARY KEY (item_id, entity_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS item_entities_entity ON item_entities(entity_id);
CREATE INDEX IF NOT EXISTS entities_key ON entities(key);
-- Counts changes to entities and their links, so what is worked out from them can be kept until they change.
CREATE TABLE IF NOT EXISTS entities_version (n INTEGER NOT NULL);
INSERT INTO entities_version SELECT 0 WHERE NOT EXISTS (SELECT 1 FROM entities_version);
CREATE TRIGGER IF NOT EXISTS entities_linked AFTER INSERT ON item_entities
    BEGIN UPDATE entities_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS entities_unlinked AFTER DELETE ON item_entities
    BEGIN UPDATE entities_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS entities_changed AFTER UPDATE ON entities
    BEGIN UPDATE entities_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS entities_removed AFTER DELETE ON entities
    BEGIN UPDATE entities_version SET n = n + 1; END;
-- People named by first name alone ("Dave"), placed with one of the people sharing that name by namesakes.py.
CREATE TABLE IF NOT EXISTS bare_names (
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    name TEXT NOT NULL,
    PRIMARY KEY (item_id, key)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS bare_names_key ON bare_names(key);
-- The text each item had when its entities were last read, so unchanged items aren't read again.
CREATE TABLE IF NOT EXISTS entity_scans (
    item_id TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
    digest TEXT NOT NULL
) WITHOUT ROWID;

-- The tags Harbour gives notes itself (auto_tags.py): the fixed list, and which notes have them. `removed` is one the
-- person took off a note, kept so it isn't given again.
CREATE TABLE IF NOT EXISTS auto_tags (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    scope TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS item_auto_tags (
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    tag_id TEXT NOT NULL REFERENCES auto_tags(id) ON DELETE CASCADE,
    removed INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (item_id, tag_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS item_auto_tags_tag ON item_auto_tags(tag_id, item_id);
-- What each note said when it was last read for tags.
CREATE TABLE IF NOT EXISTS auto_tag_reads (
    item_id TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
    digest TEXT NOT NULL,
    edited_at TEXT
) WITHOUT ROWID;

-- Links from a note's body to other items, for backlinks.
CREATE TABLE IF NOT EXISTS links (
    src TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    dst TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    PRIMARY KEY (src, dst)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS links_dst ON links(dst);

-- The people, notes and files that tasks and notes name, so a new name reaches them (renames.py). holder: a task or an
-- item. target: an item, or "contact:" and a person. name: as it is written there.
CREATE TABLE IF NOT EXISTS mention_links (
    holder TEXT NOT NULL,
    target TEXT NOT NULL,
    name TEXT NOT NULL,
    PRIMARY KEY (holder, target, name)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS mention_links_target ON mention_links(target);
-- What each of those is called, and has been called.
CREATE TABLE IF NOT EXISTS mention_names (
    target TEXT NOT NULL,
    name TEXT NOT NULL,
    current INTEGER NOT NULL,
    PRIMARY KEY (target, name)
) WITHOUT ROWID;
-- Versions of a note's body that differ from it only by a name brought up to date, until the note is next edited.
CREATE TABLE IF NOT EXISTS renamed_bodies (
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    version TEXT NOT NULL,
    PRIMARY KEY (item_id, version)
) WITHOUT ROWID;
CREATE TRIGGER IF NOT EXISTS mention_item_gone AFTER DELETE ON items BEGIN
    DELETE FROM mention_links WHERE holder = OLD.id OR target = OLD.id;
    DELETE FROM mention_names WHERE target = OLD.id;
END;

-- Dates to act on, found by auto-organise or added by the user.
-- Bookings an email said were cancelled or moved, so reminders and expected payments for them stop showing.
CREATE TABLE IF NOT EXISTS plan_changes (
    item_id TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
    who TEXT NOT NULL DEFAULT '',
    day TEXT,
    new_day TEXT,
    ref TEXT NOT NULL DEFAULT '',
    sent TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reminders (
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    due TEXT NOT NULL,
    text TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL,
    UNIQUE (item_id, due, text)
);
CREATE INDEX IF NOT EXISTS reminders_due ON reminders(done, due);
CREATE INDEX IF NOT EXISTS reminders_day ON reminders(due, text);

-- To-dos: a line of text, optionally a due date, a list, and a link to an item.
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    due TEXT,
    list TEXT,
    done INTEGER NOT NULL DEFAULT 0,
    done_at TEXT,
    item_id TEXT REFERENCES items(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS mention_task_gone AFTER DELETE ON tasks
    BEGIN DELETE FROM mention_links WHERE holder = OLD.id; END;
-- What an email made a task ask, or that it's set aside until someone replies (task_watch.py). State: waiting, until the
-- day `until`; or a question: looks_done, replied, or wait (whether to wait for an answer). `addresses` are who it's
-- waiting on, with spaces between; `link` and `subject` the email that did it.
CREATE TABLE IF NOT EXISTS task_watch (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    state TEXT NOT NULL,
    who TEXT NOT NULL DEFAULT '',
    addresses TEXT NOT NULL DEFAULT '',
    thread_id TEXT,
    link TEXT,
    subject TEXT NOT NULL DEFAULT '',
    until TEXT,
    since TEXT NOT NULL
) WITHOUT ROWID;
-- New emails not yet held against the open tasks.
CREATE TABLE IF NOT EXISTS task_mail (
    message_id TEXT PRIMARY KEY REFERENCES gmail_messages(id) ON DELETE CASCADE
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS tasks_open ON tasks(done, due);
CREATE INDEX IF NOT EXISTS tasks_item ON tasks(item_id) WHERE item_id IS NOT NULL;

-- Every word in the user's items, for correcting misspelt searches.
CREATE TABLE IF NOT EXISTS vocab (
    word TEXT PRIMARY KEY,
    n INTEGER NOT NULL DEFAULT 1
) WITHOUT ROWID;

-- Which result was opened for which search, so the same search puts it first next time.
CREATE TABLE IF NOT EXISTS search_opens (
    query TEXT NOT NULL,
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    n INTEGER NOT NULL DEFAULT 1,
    opened_at TEXT NOT NULL,
    PRIMARY KEY (query, item_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS search_opens_item ON search_opens(item_id);

-- Google Calendar events, kept here so search and Ask can find them by meaning and offline (gcal.sync).
CREATE TABLE IF NOT EXISTS calendar_events (
    account TEXT NOT NULL DEFAULT '',
    id TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    start TEXT NOT NULL,
    end TEXT,
    all_day INTEGER NOT NULL DEFAULT 0,
    link TEXT,
    guests TEXT NOT NULL DEFAULT '',
    made_from TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (account, id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS calendar_events_start ON calendar_events(start);

-- Every record (event, task, transaction...) with its meaning vector, for search by meaning (record_index.py).
CREATE TABLE IF NOT EXISTS record_index (
    key TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    id TEXT NOT NULL,
    title TEXT NOT NULL,
    date TEXT,
    link TEXT,
    text TEXT NOT NULL DEFAULT '',
    digest TEXT NOT NULL,
    vec BLOB
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS saved_searches (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    query TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- Pairs of things that don't belong together, said by the person (unrelated.py). `a` sorts before `b`.
CREATE TABLE IF NOT EXISTS unrelated (
    a TEXT NOT NULL,
    b TEXT NOT NULL,
    at TEXT NOT NULL,
    PRIMARY KEY (a, b)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS unrelated_b ON unrelated(b);
CREATE TABLE IF NOT EXISTS dup_dismissed (
    a TEXT NOT NULL,
    b TEXT NOT NULL,
    PRIMARY KEY (a, b)
) WITHOUT ROWID;

-- Answers already given to changes sent with a key, so one sent again is answered the same and not done twice.
CREATE TABLE IF NOT EXISTS answered (
    key TEXT PRIMARY KEY,
    status INTEGER,
    body BLOB,
    at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS answered_at ON answered(at);

CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Counts changes to items, their tags and search vectors, notebooks and dismissed duplicates, so whole-library work (the
-- duplicate finder, filing suggestions) can be kept until something changes.
CREATE TABLE IF NOT EXISTS library_version (n INTEGER NOT NULL);
INSERT INTO library_version SELECT 0 WHERE NOT EXISTS (SELECT 1 FROM library_version);
CREATE TRIGGER IF NOT EXISTS library_items_insert AFTER INSERT ON items
    BEGIN UPDATE library_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS library_items_update AFTER UPDATE ON items
    BEGIN UPDATE library_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS library_items_delete AFTER DELETE ON items
    BEGIN UPDATE library_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS library_chunks_insert AFTER INSERT ON chunks
    BEGIN UPDATE library_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS library_chunks_delete AFTER DELETE ON chunks
    BEGIN UPDATE library_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS library_notebooks_insert AFTER INSERT ON notebooks
    BEGIN UPDATE library_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS library_notebooks_update AFTER UPDATE ON notebooks
    BEGIN UPDATE library_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS library_notebooks_delete AFTER DELETE ON notebooks
    BEGIN UPDATE library_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS library_dup_dismissed_insert AFTER INSERT ON dup_dismissed
    BEGIN UPDATE library_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS library_dup_dismissed_delete AFTER DELETE ON dup_dismissed
    BEGIN UPDATE library_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS library_item_tags_insert AFTER INSERT ON item_tags
    BEGIN UPDATE library_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS library_item_tags_delete AFTER DELETE ON item_tags
    BEGIN UPDATE library_version SET n = n + 1; END;
"""


# Columns added after the first release; ALTER TABLE keeps existing databases working.
MIGRATIONS = {
    "files": {"markdown": "TEXT NOT NULL DEFAULT ''"},
    # The model and title the stored passages were embedded with: while both hold, an unchanged passage keeps its
    # vector when the item is edited.
    "embed_state": {"context": "TEXT"},
    # How much of the email item's text is the email itself, the rest being its attachments' text.
    # account: which Google account it came from, '' for the main one (importers.gdrive).
    "gmail_messages": {"body_chars": "INTEGER", "automated": "INTEGER NOT NULL DEFAULT 0",
                       "account": "TEXT NOT NULL DEFAULT ''"},
    "drive_files": {"account": "TEXT NOT NULL DEFAULT ''"},
    # edited_at: when the title or text was last changed, unlike updated_at, which background work also moves.
    # icon: an emoji the person chose to show before the title, '' for none.
    "items": {"extracted_markdown": "TEXT NOT NULL DEFAULT ''", "edited_at": "TEXT", "icon": "TEXT NOT NULL DEFAULT ''"},
    # The front of a notebook (notebook_covers). cover_key to cover_credit: a photo someone gave it. cover_drawing: the
    # drawings chosen for it, joined by commas, null until the AI has been asked; cover_by_hand: someone chose it.
    "notebooks": {"cover_key": "TEXT", "cover_at": "TEXT", "cover_credit": "TEXT NOT NULL DEFAULT ''",
                  "cover_drawing": "TEXT", "cover_by_hand": "INTEGER NOT NULL DEFAULT 0"},
    # birthday: "1990-03-14", or "03-14" when the year isn't known.
    # The rest is for people added in Harbour (google_people.py): who they are in Google and in which account; what the
    # two last agreed on (JSON) and when Google last changed; and where making or deleting them there has got to.
    "contacts": {"birthday": "TEXT NOT NULL DEFAULT ''", **{f"google{k}": "TEXT NOT NULL DEFAULT ''" for k in (
        "", "_account", "_base", "_at", "_state", "_sent")}},
    # guests: the addresses of everyone else invited, with spaces between.
    "calendar_events": {"guests": "TEXT NOT NULL DEFAULT ''", "made_from": "TEXT NOT NULL DEFAULT ''"},
    "jobs": {"priority": "INTEGER NOT NULL DEFAULT 0", "run_after": "TEXT"},
    # When it had been edited as it came in, which in Harbour's own export it can have been.
    "import_items": {"edited_at": "TEXT"},
    "reminders": {"calendar_link": "TEXT"},
    "tasks": {"repeat": "TEXT", "repeat_day": "INTEGER", "priority": "INTEGER NOT NULL DEFAULT 0", "parent_id": "TEXT",
              # "HH:MM" on the day it is due, wherever the person is; only ever set along with due.
              "time": "TEXT",
              # What it was made from when that isn't an item, such as an email: its address and what it is called.
              "link": "TEXT", "link_title": "TEXT",
              # The day it was for when Home first moved it to the next one along with others. Choosing a day clears it.
              "put_off": "TEXT",
              # When the person was last asked whether they still want it (old_tasks.py).
              "asked_on": "TEXT",
              # What the person called it, for a line on the shopping list that something else wrote or put an amount to
              # (shopping.py).
              "asked_for": "TEXT"},
}
