# Modules

Harbour is a core with features added as modules. A module is one folder holding everything for a feature: its
API, its tables, its screens and its tests. Cooking, Habits, Journal, Plants, Money (`finance`), Email (`mail`) and Calendar are modules.

- Core modules are in `backend/app/core/`, one file each (library, tasks, reminders, voice, Google and so on).
  Every Harbour has them.
- Extra modules are in `modules/` at the top of the repository. Removing a module's folder and rebuilding the web
  app removes the feature. Its tables and data stay in the database.

Cooking, Habits, Journal, Plants, Money and Email are optional: each can be turned off in Settings → Modules, per library. A module turned off adds
nothing to the web app (links, pages, new kinds, layouts, a line on Home), the brief or the clipper. Its routes, tables, jobs and
data stay, so turning it back on brings everything back. Calendar is a module but stays on.

Core code never imports a module. It asks for the modules that are present and uses what each one declares.

## A module's folder

```
modules/cooking/
  backend/__init__.py    sets `module = Module(name="cooking", ...)`
  backend/routes.py      API routes
  frontend/index.tsx     default-exports `defineModule({ name: 'cooking', ... })`
  tests/                 pytest files, run with the core's
```

Either half is optional. The folder name is the module's name on both sides.

## Backend

The backend half is a Python package, imported as `app.modules.<name>.backend`. It imports core code by its full
name (`from app import items`) and its own files relatively (`from . import recipes`).

`Module` (in `backend/app/modules/__init__.py`) takes:

| Field | What it adds |
| --- | --- |
| `optional` | `True` if it can be turned off in Settings (set `optional` on the frontend half too) |
| `routes` | API routes, written on a `Routes()` object the same way as on a FastAPI app |
| `schema` | SQL that makes the module's tables, run each time a library is opened |
| `columns` | Columns added to those tables after the first release |
| `upgrade` | Any other change to those tables, checked for each time a library is opened |
| `jobs` | Background job handlers, by job type |
| `tick` | Called about once a minute for each library using the module, to queue recurring work |
| `units_changed` | Called when someone chooses metric or imperial, for text the module keeps with amounts in it. Cooking rewrites its lines on the shopping list |
| `watch` | Called about every 15 seconds, to notice outside changes quickly (Email checks Gmail's history id, Calendar what changed in Google Calendar). One small request per account at most |
| `new_mail` | Called with a mail account in effect the moment its mailbox says something has happened there, where it can (Gmail) |
| `start_library` | Something to run for each library when the server starts |
| `capabilities` | Fields added to `GET /api/settings` |
| `brief` | Fields added to the morning brief |
| `clip_page` | A chance to save a clipped web page the module's own way |
| `clipped_note` | A look at a page just saved as a plain note |
| `clip_fields` | Fields the module adds to a clip's result |
| `forget_secrets` | Takes the module's keys and tokens out of a copy of the database that leaves the computer (the Drive backup). |
| `records` | The module's own records (transactions, plants...) that match the words of a search or a question, so search and Ask find them. Journal leaves this out on purpose: its entries are private |
| `exports` | What it keeps that isn't a note, as plain files for the export (`Part` in `app/export.py`): a table of payments, a file for each day of the Journal. It gets its own tick on the settings page, and in `tables` every table that has to come back when the export is imported (`Kept` in `app/portable.py`) |
| `alerts` | What to alert the person about on their phone, and when, as `Alert`s from `app/alerts.py`. Calendar gives events this way |
| `spoken` | What the module does when asked in Quick add, without an AI: how to spot a request for it, and how to save what was asked. The Journal takes entries this way, Calendar events, Habits and Plants ticks, and Cooking planned meals. With `names_people`, a person called by first name is written in full |
| `typed` | What the module does when asked in Quick add, read by an AI, each a `Typed` from `app/spoken.py`: what to tell the AI it is for, how to check what the AI filled in, and how to save it. Calendar adds events and trips this way, Email starts drafts |
| `goes_with` | What of the module's goes with a receipt that is opened, such as its payment, shown as a line on the receipt |
| `tools` | Tools for AI agents, added to the MCP server: plain functions whose names, types and docstrings the agent reads. Cooking saves a recipe this way |
| `task_names` | What the module's own tasks are about (the plant to water), so that name stands out on the task and opens it |
| `names` | What the module keeps that can be named after an @ while writing (each plant), offered below people and notes |
| `previews` | By tag, how a note the module lays out reads in lists, without its template's empty fields. A blank one, still titled "New" and its tag, is deleted when it's left |
| `item_tables` | The module's tables whose `item_id` means a note is in use (a planned meal), so it's never deleted as empty |

Routes are added after the core's, so a module cannot take over a core address.

## Frontend

The frontend half is built into the web app by `pnpm build`. It imports the app's code as `@/…`
(`import { api } from '@/api'`) and packages by name.

`defineModule` (in `frontend/src/module.ts`) takes:

| Field | What it adds |
| --- | --- |
| `optional` | How Settings offers it, for a module that can be turned off: icon, label and a sentence |
| `pages` | Pages, by path |
| `links` | Links in the sidebar, and optionally the rail and command palette. Links with the same `group` ("Daily" or "Life", or one of your own) fold under one sidebar entry. People can reorder, hide or move these under More, and move single links between groups or out of them; entries are named `link:<label>` or `group:<group>`, so renaming a link or group resets its place. `home` is where its button usually is on Home, lowest first (`home: false` to only offer it there) |
| `search` | A kind of thing that can be searched by itself (`SearchPlace`, or several): which pages are about it and how to find some. Search opened from those pages lists it first, and it gets a pill in every search. `private: true` keeps it to its own page, as the Journal does |
| `newKinds` | A kind of note to make, offered in the add menu and the command palette |
| `addLinks` | Something added often enough to be a tile in the add menu, beside a note and a task: icon, label and the address that starts one (`/journal?write=1`) |
| `itemLayouts` | A view shown in place of the editor for notes with a tag, and how to tell when nothing has been filled in, so one left blank is deleted |
| `itemActions` | Entries in an item's menu |
| `listHeaders` | Something shown above the item list for one notebook; `photos: true` opens that notebook as photo tiles until someone picks a list, and `title` names the page |
| `shoppingIn` | The module's page that the shopping list is a tab of: its title, its icon and what goes under them. Cooking has it |
| `homeLine` | A short sentence on Home, only for something the day turns on, such as tonight's dinner. `with: true` says it also reads after “with” (“A clear day, with risotto for dinner”) |
| `today` | Small things for today, ticked off on Home as pills: which are for this part of the day, which are done, and how to tick one. Habits has it |
| `offline` | What its pages keep on the device, to open at once and with no connection: the start of its query keys, which of those are large enough to come back just after the app opens (`keepLater`), and optionally what to fetch ahead in the background |
| `clipLabel` | What the clipper says after saving a page the module took |
| `PersonMail` | All of someone's email, listed under their details when they're opened, or with `few` the latest ones under an event. Email provides it |
| `waiting` | Who is waiting for a reply, for the sentence at the top of Contacts. Email provides it |
| `shortcuts` | Keys that work on its pages, listed in the shortcuts menu under a title. A sidebar link's `key` is the letter that goes there after G |
| `opens` | For a link to something the module shows itself (an email in Gmail), what to add to the page's query so `Overlay` shows it over the page |
| `Invitation` | An invitation shown above the email it came in, to answer there. The email module draws it with the email's calendar file; Calendar provides it |
| `NewEvent` | The form for adding an event, opened over an email or a meeting's action items with what is known filled in, and what the event is made from. Calendar provides it |
| `Overlay` | A component on every page, for what `opens` asks for |

On a phone the floating + adds what the page is about: a page calls `useAddHere('Habit', run)` (`@/lib/addHere`), and leaves its own
button out of the header while that returns true.

A module that adds fields to `GET /api/settings`, the brief or a clip's result declares them by extending the
`Capabilities`, `Brief` or `ClipResult` interface (see `modules/cooking/frontend/api.ts`).

A module's pages use the app's shared parts so they look and move like the rest of Harbour: `PageHeader` and
`HeaderButton` (`@/components/PageHeader`), `Card`, `Sheet`, `EmptyState`, `Tabs` and `Loading`. See
"Building a page" in `docs/design-system/README.md`.

Import everything statically. The Android app loads the UI from the server, and a chunk fetched later can be gone
after the next build.

## Tests

`cd backend && uv run pytest` runs the core's tests and every module's. One module: `uv run pytest ../modules/cooking`.
Test file names must be unique across modules. Frontend tests (`*.test.ts` in a module's `frontend/`) run with
`pnpm test`, and `pnpm lint` covers module code.

## Adding a module

1. Make `modules/<name>/backend/__init__.py` with `module = Module(name="<name>", ...)`.
2. Make `modules/<name>/frontend/index.tsx` with `export default defineModule({ name: '<name>', ... })`.
3. Restart the server and run `pnpm build` in `frontend/`.

## Not modules yet

Receipts are still part of the core, since Gmail feeds them. Two small things in the core still know about
recipes: the `save_web_page` tool's description for AI agents, and the "new recipe" entry in the placeholder titles
in `connections.py`.
