# Contributing to Harbour

Thanks for helping. Small fixes can go straight to a pull request. For a new feature or a change to how something looks or works, please open an issue first, so nobody builds something that won't fit. [Principles](docs/principles.md) says what Harbour is for and how it should feel: calm and simple comes before showing more.

## Run it for development

You need [uv](https://docs.astral.sh/uv/), Node.js 22.12 or newer, and pnpm. Tesseract, OCRmyPDF and ffmpeg are optional: without them scans and recordings aren't read, and their tests are skipped.

```bash
cd frontend && pnpm install && pnpm build && cd ..
cd backend && uv sync
HARBOUR_DATA_DIR=/tmp/harbour-dev uv run harbour demo     # made-up notes, away from your own library
HARBOUR_DATA_DIR=/tmp/harbour-dev uv run harbour serve --reload
```

In another terminal, `cd frontend && pnpm dev`, and open http://localhost:5173. It reloads as you edit, and passes API calls to port 8000.

## Where things are

```
backend/app/
  main.py         the server: who may reach it, file serving, MCP mount, static frontend
  core/           API routes of the features every Harbour has, one file each
  modules/        loads the extra features in modules/
  items.py        items, files, tags, notebooks, and their keyword index (SQLite FTS5)
  listing.py      lists of items, searched or not, and the rows they show
  search/         understanding a search (filters like tag:, dates, spelling), ranking the matches, snippets
  extract.py      PDF text, OCR, Word docs, Whisper transcription
  meetings.py     meeting recordings written up as notes; speakers.py tells the voices apart
  organise.py     Claude auto-organise
  auto_tags.py    the few tags Harbour gives notes itself, from one list
  ai.py           asking the chosen AI; every AI feature goes through it
  private.py      what is never sent off this computer, and the patterns that spot it
  quickadd.py     what "call Sam tomorrow #work" means; tasks.py stores it
  clip_html.py    tidying a clipped page's layout; article.py finds the article in it
  jobs/           what background work does: reading files, indexing, syncing
  worker.py       runs the background jobs, which are stored in SQLite
  storage.py      local and S3 storage
  mcp_server.py   MCP tools
  importers/      notes from other apps (archive.py opens an export, apps.py and notion.py know each app's), Google Drive
frontend/src/     React + TanStack Query + TipTap + Tailwind
  shell/          what is around every page: sidebar, shortcuts, uploads, sharing
  pages/          one file a page, with its parts in a folder of the same name
  components/     parts used by more than one page (list/ for lists of notes, item/ for an open one)
  api/            calls to the server and the types they use
modules/          extra features, one folder each: Cooking, Mail, Money and more (see docs/modules.md)
frontend/android/ Android app (Capacitor)
frontend/ios/     iPhone and iPad app (Capacitor)
mac/              Mac app (Swift, AppKit + WebKit)
desktop/          Windows and Linux app (Rust, Tauri)
extension/chrome/ Chrome extension
extension/raycast/ Raycast extension
site/             the website
```

[docs/modules.md](docs/modules.md) says how to write a module, and the [style guide](docs/design-system/README.md) covers colour, type, motion and the shared parts pages are built from. `AGENTS.md` has notes for AI coding agents that are useful to people too.

## Tests

```bash
cd backend && uv run pytest -n 4 --dist loadfile
```

This runs the core's tests and each module's (`modules/*/tests`), several files at a time; leave the options out to run them one by one. Tests that need something the machine lacks (Tesseract, PyTorch, macOS `say`) are skipped. How tests are set up, and what makes a good one here:

- `backend/app/testing.py` gives each test an empty library of its own, in a temporary folder. A test makes everything it checks, so it passes alone and in any order, and no test can open your real library.
- Test what a person would notice, through the API or the page, with only the outside world (Google, banks, AI) stood in for. A test should fail when the behaviour breaks, and not when the code behind it is rearranged. Before keeping one, break the code and see it fail.
- `backend/tests/libraries` holds small libraries made by older versions of Harbour. `test_upgrade.py` opens each with the current code, so a change to the tables that would break an existing install fails there.
- `frontend/src/testing` has a stand-in for the notes server and a clock tests control, for saving, retrying and undoing.

Frontend unit tests: `cd frontend && pnpm test`.

Browser tests run the built app against a fresh, empty server (first time: `npx playwright install chromium`):

```bash
cd frontend && pnpm test:e2e
```

## Pull requests

- Keep each to one thing, and say what changes for someone using Harbour. Add a screenshot if it looks different.
- Run the server tests, `pnpm test`, `pnpm lint` and `pnpm build`. They also run on the pull request.
- Add a test for a bug you fix.
- Use made-up names, emails and amounts in tests, issues and screenshots, never real ones.
- Work for everyone's library, not one person's. Build the general fix, with the case you found as its test.
- AI-written code is fine if you've read it, run it and can explain it.

By contributing, you agree that your work is shared under Harbour's [licence](LICENSE).
