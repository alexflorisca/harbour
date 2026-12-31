"""Features that are added to Harbour as modules.

A module is a folder in `modules/` at the top of the repository, such as `modules/cooking`. Its `backend` package
sets `module` to a `Module` saying what it adds; its `frontend` folder does the same for the web app (see
`frontend/src/modules.ts`). Removing the folder removes the feature. Core code never imports a module: it asks
`load()` for them and calls what each one declares.
"""

import importlib
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import sqlite3

    from fastapi import FastAPI

    from ..alerts import Alert
    from ..export import Part
    from ..spoken import Spoken, Typed

log = logging.getLogger(__name__)

FOLDER = Path(__file__).resolve().parents[3] / "modules"
# A module's code imports as app.modules.<name>.backend, wherever the modules folder is.
__path__.append(str(FOLDER))


class Routes:
    """A module's API routes, declared as on a FastAPI app: `@routes.get("/api/things")`. The server adds them to
    itself when it starts, so they are matched and served exactly as routes written on the app."""

    def __init__(self) -> None:
        self._declared: list[tuple[str, str, dict, Callable]] = []

    def _declare(self, method: str, path: str, options: dict) -> Callable[[Callable], Callable]:
        def keep(endpoint: Callable) -> Callable:
            self._declared.append((method, path, options, endpoint))
            return endpoint

        return keep

    def get(self, path: str, **options) -> Callable[[Callable], Callable]:
        return self._declare("get", path, options)

    def post(self, path: str, **options) -> Callable[[Callable], Callable]:
        return self._declare("post", path, options)

    def put(self, path: str, **options) -> Callable[[Callable], Callable]:
        return self._declare("put", path, options)

    def patch(self, path: str, **options) -> Callable[[Callable], Callable]:
        return self._declare("patch", path, options)

    def delete(self, path: str, **options) -> Callable[[Callable], Callable]:
        return self._declare("delete", path, options)

    def add_to(self, app: "FastAPI") -> None:
        for method, path, options, endpoint in self._declared:
            getattr(app, method)(path, **options)(endpoint)


@dataclass(frozen=True)
class Named:
    """Something of a module's that has a name."""

    name: str
    address: str
    """Where it opens, which has to stay the same when its name doesn't: "/plants?plant=1"."""
    label: str
    """What it is, in a word, beside its name in the list: "Plant"."""
    icon: str
    """An emoji, drawn as a line."""


@dataclass(frozen=True)
class Module:
    name: str
    """The module's folder name."""
    optional: bool = False
    """Whether it can be turned off in Settings. Turned off, it adds nothing to the brief or the clipper, and the web
    app leaves it out; its routes, tables and data stay, so turning it back on brings everything back."""
    routes: Routes | None = None
    """API routes, served alongside the core ones."""
    schema: str = ""
    """SQL that makes the module's tables, run each time a library is opened: use CREATE TABLE IF NOT EXISTS."""
    columns: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    """Columns added to the module's tables after its first release, as {table: {column: definition}}."""
    upgrade: "Callable[[sqlite3.Connection], None] | None" = None
    """For a change to the module's tables that `columns` can't make. Called each time a library is opened, once its tables
    and columns are there, so it must first check whether there is anything to do."""
    jobs: Mapping[str, Callable[[str | None, dict], None]] = field(default_factory=dict)
    """Background job handlers by job type, each called with the job's item id and payload."""
    tick: Callable[[], bool] | None = None
    """Called about once a minute for each library that uses the module, to queue recurring work. Returns True if
    it queued a job."""
    watch: Callable[[], bool] | None = None
    """Called about every 15 seconds for each library that uses the module, to notice changes elsewhere quickly (new
    mail, say). It must be cheap: one small request at most. Returns True if it queued a job."""
    new_mail: Callable[[], bool] | None = None
    """Called with a mail account in effect, the moment its mailbox says that something has happened there. Returns True if it
    queued a job."""
    start_library: Callable[[], None] | None = None
    """Run for each library when the server starts, and when someone signs in for the first time."""
    capabilities: Callable[[], dict] | None = None
    """Fields added to GET /api/settings, which the web app reads on opening."""
    units_changed: Callable[[], None] | None = None
    """Called when the person has chosen metric or imperial, to say again what the module has written with amounts in it."""
    mail_joined: "Callable[[sqlite3.Connection, str, str], None] | None" = None
    """Called with (connection, conversation, the one it turned out to be part of) while both are being joined in the
    database, to move what is kept about the first to the second. Only mailboxes whose server doesn't keep conversations
    need this."""
    brief: Callable[[date], dict] | None = None
    """Fields added to the morning brief for a day."""
    clip_page: Callable[..., dict | None] | None = None
    """Called with (html, url, title=, notebook_id=, tags=) before a web page is saved as a plain note. Returning
    clip's result ({"id", "existing", ...}) means the module saved the page its own way."""
    clipped_note: "Callable[[sqlite3.Connection, str, str, str], bool] | None" = None
    """Called with (connection, item id, html, url) once a page is saved as a note, in the same transaction. True
    means the module will work on the note, so it isn't also sent to be organised."""
    clip_fields: Mapping[str, object] = field(default_factory=dict)
    """Fields the module adds to a clip's result, with the value each has when the module didn't take the page."""
    forget_secrets: "Callable[[sqlite3.Connection], None] | None" = None
    """Called with a copy of a library's database that is about to be kept somewhere else (the Drive backup), to
    remove passwords, tokens and keys the module holds. What needed them should then say it must be connected again."""
    forget_unsent: "Callable[[sqlite3.Connection], None] | None" = None
    """Called with a copy of a library's database that is about to be kept as a backup, to take out whatever was waiting
    to be sent or changed elsewhere (an email, say), so restoring the copy doesn't do it again."""
    records: Callable[[list[str]], list[dict]] | None = None
    """Called with the words of a search or a question; returns the module's own records (not notes) that might
    match, newest first, so search and Ask find them. Called with no words, it returns every record, for the
    meaning index. See `app.records` for a record's fields and `records.like` for narrowing a table by the words
    (it keeps every row when there are none)."""
    exports: "Part | None" = None
    """What the module keeps that isn't a note, as plain files for the export. See `app.export.Part`. Anything the person
    has written, added or had gathered for them belongs in it, and its `tables` in what brings it back."""
    alerts: "Callable[[], list[Alert]] | None" = None
    """What to alert the person about on their phone: whatever is coming in the next few days or came in the last hour. See
    `app.alerts`. Phones ask every quarter of an hour, so it must be quick, from the module's own tables."""
    spoken: "Spoken | None" = None
    """What the module does when asked aloud, such as adding a journal entry. See `app.spoken`."""
    typed: "tuple[Typed, ...]" = ()
    """What the module does when asked in plain words, which an AI reads. See `app.typed`."""
    tools: tuple[Callable, ...] = ()
    """Tools for AI agents, added to the MCP server: plain functions whose names, types and docstrings the agent reads."""
    task_names: Callable[[list[dict]], dict[str, tuple[str, str]]] | None = None
    """Called with tasks being shown; returns, by task id, what each of the module's own is about: the name as the task has
    it, and the address that opens it. The name then stands out and is a link, as names picked after an @ are."""
    names: "Callable[[], list[Named]] | None" = None
    """Everything of the module's that can be named after an @ while writing, such as each plant. Call `renames.follow()`
    once one has another name, so it reaches the tasks and notes that name it."""
    goes_with: Callable[[str], list[dict]] | None = None
    """Called with the id of a receipt being opened; returns what the module has that goes with it, each with a `text`, the
    `day` (yyyy-mm-dd) and the `link` that opens it: the payment, say."""
    previews: Mapping[str, Callable[[str], str]] = field(default_factory=dict)
    """List previews by tag, for notes the module lays out: each turns a note's text into the line shown under its
    title in lists, so a template's empty fields and headings don't show there. One left blank, with an empty
    preview and still titled "New" and its tag, is deleted (see `items.discard_if_empty`)."""
    item_tables: tuple[str, ...] = ()
    """The module's tables whose `item_id` means a note is in use, so it is kept even if nothing is written in it."""


_loaded: list[Module] | None = None


def names() -> list[str]:
    """Modules with backend code, in the order they load."""
    if not FOLDER.is_dir():
        return []
    return sorted(p.name for p in FOLDER.iterdir() if (p / "backend" / "__init__.py").is_file())


def load() -> list[Module]:
    """Every module in the modules folder, imported the first time this is called."""
    global _loaded
    if _loaded is None:
        found = []
        for name in names():
            module = importlib.import_module(f"{__name__}.{name}.backend").module
            if module.name != name:
                raise RuntimeError(f"modules/{name} calls itself {module.name!r}; the name must match its folder")
            found.append(module)
        _loaded = found
        if found:
            log.info("modules: %s", ", ".join(m.name for m in found))
    return _loaded


def forget_secrets(conn: "sqlite3.Connection") -> None:
    """Take every module's keys and tokens out of a copy of a library's database."""
    for m in load():
        if m.forget_secrets:
            m.forget_secrets(conn)


def forget_unsent(conn: "sqlite3.Connection") -> None:
    """Take what every module had waiting to go out from a copy of a library's database."""
    for m in load():
        if m.forget_unsent:
            m.forget_unsent(conn)


OFF_KEY = "modules_off"


def off() -> list[str]:
    """Optional modules this library has turned off."""
    from ..db import kv_get

    try:
        names_off = json.loads(kv_get(OFF_KEY) or "[]")
    except ValueError:
        return []
    return [m.name for m in load() if m.optional and m.name in names_off]


def set_on(name: str, on: bool) -> list[str]:
    """Turn an optional module on or off for this library, and return the ones now off."""
    from ..db import kv_set

    module = next((m for m in load() if m.name == name), None)
    if not module or not module.optional:
        raise KeyError(name)
    names_off = [n for n in off() if n != name] + ([] if on else [name])
    kv_set(OFF_KEY, json.dumps(sorted(names_off)) if names_off else None)
    return off()


def on() -> list[Module]:
    """The modules this library uses: every one, less the optional ones turned off."""
    names_off = off()
    return [m for m in load() if m.name not in names_off]


def mail_joined(conn: "sqlite3.Connection", thread: str, into: str) -> None:
    for m in load():
        if m.mail_joined:
            m.mail_joined(conn, thread, into)


def units_changed() -> None:
    for m in load():
        if m.units_changed:
            try:
                m.units_changed()
            except Exception:
                log.exception("%s couldn't change its units", m.name)


def job_handler(job_type: str) -> Callable[[str | None, dict], None] | None:
    return next((m.jobs[job_type] for m in load() if job_type in m.jobs), None)


def create_tables(conn: "sqlite3.Connection") -> None:
    """Make each module's tables in a library's database, and add columns they have gained since."""
    for m in load():
        if m.schema:
            conn.executescript(m.schema)
        for table, columns in m.columns.items():
            existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for column, ddl in columns.items():
                if column not in existing:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
        if m.upgrade:
            m.upgrade(conn)


def tick() -> bool:
    """Lets each module this library uses queue its recurring work."""
    queued = False
    for m in on():
        if m.tick:
            try:
                queued = m.tick() or queued
            except Exception:
                log.exception("%s couldn't schedule its work", m.name)
    return queued


def watch() -> bool:
    """Lets each module this library uses look for changes it should pick up straight away."""
    queued = False
    for m in on():
        if m.watch:
            try:
                queued = m.watch() or queued
            except Exception:
                log.exception("%s couldn't check for changes", m.name)
    return queued


def new_mail() -> bool:
    """Tells each module this library uses that something has happened in the mailbox in effect."""
    queued = False
    for m in on():
        if m.new_mail:
            queued = m.new_mail() or queued
    return queued


def start_library() -> None:
    for m in load():
        if m.start_library:
            m.start_library()


def capabilities() -> dict:
    return {k: v for m in load() if m.capabilities for k, v in m.capabilities().items()}


def named() -> list[Named]:
    """Everything that can be named after an @ in the modules this library uses."""
    return [n for m in on() if m.names for n in m.names()]


def going_with(item_id: str) -> list[dict]:
    """What the modules this library uses have that goes with a receipt."""
    found = []
    for m in on():
        if m.goes_with:
            try:
                found += m.goes_with(item_id)
            except Exception:
                log.exception("%s couldn't say what goes with a receipt", m.name)
    return found


def item_tables() -> list[str]:
    """Tables of every module, on or off, that say a note is in use."""
    return [table for m in load() for table in m.item_tables]


def previews() -> dict[str, Callable[[str], str]]:
    return {tag: f for m in load() for tag, f in m.previews.items()}


def brief(day: date) -> dict:
    return {k: v for m in on() if m.brief for k, v in m.brief(day).items()}
