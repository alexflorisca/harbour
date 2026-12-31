"""The modules every Harbour has. Extra ones live in the `modules` folder at the top of the repository."""

from ..modules import Module
from . import (
    accounts, alerts, app_keys, ask, claude_app, drive, files, gmail, google, library, mailboxes, meetings, notebooks, organise, people, receipts, recordings, reminders,
    system, tasks, today, unrelated, voice,
)

# In the order their routes are added to the server.
MODULES: list[Module] = [m.module for m in (
    system, library, files, notebooks, reminders, voice, tasks, ask, people, organise, today, receipts, meetings, recordings, google, mailboxes,
    gmail, drive, accounts, alerts, unrelated, claude_app, app_keys,
)]
