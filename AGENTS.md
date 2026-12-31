# Agent notes

Read `docs/principles.md` first: what Harbour is for, and how it should feel, behave and be built. `CONTRIBUTING.md` says how to run and test it.

## Android app: when a new APK is needed

The Android app (`frontend/android/`, Capacitor) is a native shell that loads the UI from the Harbour server at the address in `HARBOUR_SERVER_URL`. It does not bundle the web build.

**No new APK needed** for web or backend changes. Run `pnpm build` in `frontend/`, restart the server if backend code changed, and the app picks it up. The app itself is kept on the device by a service worker (`src/offline/sw.js`), so after a build it opens on the old version, fetches the new one, and switches to it by itself within seconds: at once if it hasn't been touched, otherwise at the next page (`src/offline/appShell.ts`). It looks on opening, on coming back from the background, and every five minutes.

**A new APK is needed** when the native shell changes:

- The server address changes (it is baked in at build time).
- A Capacitor plugin is added or upgraded.
- Android permissions change in `AndroidManifest.xml`.
- The app icon, name or splash screen changes.
- Capacitor itself is upgraded.
- What the phone does with the app closed changes: fetching alerts (`PhoneRefresh.java`) and showing them (`Alerts.java`). What is alerted about is worked out on the server, in `backend/app/alerts.py`.
- How the phone's recordings are found and sent (`Recordings.java`, `RecordingsJob.java`) changes.
- The home screen widgets, or the boxes they open over the home screen (a task, a journal entry, Speak, AI add), change.

Raise `harbourVersion` in `frontend/android/app/build.gradle` with any of these. Once merged, `.github/workflows/android.yml` signs and releases that version, and installing it over the old one keeps the login. `docs/apps.md` has the command for a test build, which has its own id and sits beside the released app.

The signing key is only in the `android-release` environment, which only `main` can use. Don't use `pull_request_target`, and run nothing but signing in the job that has the key.

## iPhone app: when it has to be built again

`frontend/ios/` works the same way, and needs building again for the same kinds of change: Capacitor or its plugins (`pnpm ios:sync` rewrites `CapApp-SPM/Package.swift`; commit it), anything in Swift, `Info.plist`, or the server's address. It is built with Xcode, so there's no file to hand out. Its own plugins are in `frontend/ios/App/App/Plugins`, under the names the Android ones have where they do the same thing. A plugin the web app looks for that iOS lacks (`ShareTarget`, `Alerts`) is simply not there.

The `ios` job in `.github/workflows/checks.yml` builds it and tries it in a simulator, with pictures. Start it by hand with `only` set to `ios`; a Mac isn't needed.

## Native plugins in web code

When web code uses a native plugin, guard it with `Capacitor.isPluginAvailable('Name')` (or a platform check like `canScan` in `src/lib/scanner.ts`), so an older APK without that plugin degrades instead of erroring.

Import Capacitor plugins statically, not with `import()`. The app loads the UI from the server, and each build deletes the previous build's chunks, so a lazily loaded chunk can vanish while the app is open.

## Modules

Cooking, Habits, Journal, Plants, Money (`finance`), Email (`mail`) and Calendar are modules in `modules/`, each with its own backend, frontend and tests; `docs/modules.md` says what a module can add. Core code (`backend/app`, `frontend/src`) must not import from `modules/`: add a field to `Module` or `defineModule` instead, and call that. Module frontends import the app as `@/…`.

## Tasks on shared lists

A list shared between people stays in the library of whoever shared it (`backend/app/shared_lists.py`). Read and change tasks through `app/tasks.py`, which reaches those too. SQL on the `tasks` table sees only the person's own, so a new query that lists tasks goes through `shared_lists.gather`, and keeps to the list it is given.

## The shopping list

Everything to buy goes on one list in Tasks, found by `shopping.the_list()` (`backend/app/shopping.py`), never by a name. `tasks.add` keeps each thing on it once and adds up amounts; what the person asked for (`tasks.asked_for`) is kept apart from what the meals need (`meal_shopping`). How people ask for it is read in `shopping_words.py`, and as they type in `frontend/src/lib/quickadd.ts`; both are tested on `backend/tests/quickadd_shopping.json`. Amounts are added up and put in the person's units in `measures.py`, and `aisles.py` knows where in a shop each thing is.

## What a task is about

`backend/app/task_about.py` works out who and which organisations a task names, what it was made from, and which emails go with it and why. Use it for anything that says something about a task, rather than matching its words again. It leaves out what isn't clear.

Before merging a change to what goes with a task, event, person or payment (`task_about.py`, `task_needs.py`, `related.py`, the finance module's `receipts.py`), run `scripts/match_check.py --against origin/main` where there is a real library, and look at what is lost. Its titles are private: only its numbers go in a pull request.

Whether two names are the same shop or company, or a sentence names one, is answered by `backend/app/place_names.py`.

What people say doesn't belong is kept by `backend/app/unrelated.py`. Anything new that shows things together leaves those pairs out, and offers `Beside` (`frontend/src/components/Beside.tsx`) to take one away.

## Sending text out

Ask the AI only through `ai.ask_json` or `ai.client()`, which cut private details out. Work Harbour starts by itself also skips an item when `ai.elsewhere() and private.sensitive(title, text)`; something the person asks for leaves out items that are `private.withheld` and says so. A picture can't be checked by `ai.client()`, so read its text here first. Add any new place data goes to `docs/privacy.md`.

## What the internet can reach

With `HARBOUR_OPEN_TO_CLAUDE` on, Harbour's address is open to the internet for Claude's apps, and `backend/app/door.py` is all that stands in front of the app. It answers every request from outside itself and passes none on. Keep it that way: don't add a path to it without a security review, and run `backend/tests/test_door.py`, which tries every route from outside. The Claude plugin is in `extension/claude`; a tool its skill names has to exist.

## Keys for small apps

The Raycast extension (`extension/raycast`) signs in with a key that may make only the requests in `MAY` in `backend/app/app_keys.py`. Renaming or changing one of those routes means changing the extension too. Don't add one that deletes, sends, changes settings, or reads the journal or Money.

## UI design

Follow `docs/design-system/README.md` for colours, type, depth and motion when changing the frontend: one accent hue, `danger` only for not saved, destructive or recording, three shadows (`shadow-card`, `shadow-lift`, `shadow-float`), one scrim, and motion on `ease-sheet` with `ease-spring` only for confirming a tap. Build pages, core or module, from the shared parts: `PageHeader` and `HeaderButton`, `Card`, `Sheet`, `EmptyState`, `Tabs`, `Loading`, `PlaceholderRows`; see "Building a page" in that README. Update that folder when the tokens in `frontend/src/index.css` or those components change.

## Working offline

The app opens from what is kept on the device and works with no connection (`frontend/src/offline/`; the "Offline" line in `docs/features.md` says what for). When adding to it:

- A query whose page should open at once, or offline, needs its key in `kept()` in `saved.ts`, or in the module's `offline.keep`.
- A change that makes sense offline goes through `sendOrKeep` in `outbox.ts`, with a function that shows it on the pages meanwhile. Anything it creates sends an `id` made on the device. The server makes each change once however often it is sent (`backend/app/once.py`).
- Opening mustn't flash. `opening.js` sets the theme before the first paint, `startAtHome` picks the page before anything is drawn, and `main.tsx` skips the entrance animations of the first drawing. What decides how the first screen looks belongs there, not in an effect.
- Losing the connection for a few seconds is ordinary when a phone wakes. `useReach` knows at once, for what a page does about it; `useLostTouch` waits ten seconds, for anything that tells someone.
- Use `Loading` rather than `PlaceholderRows` for a page's first load, so it says something when there is no connection.
- What is kept of Google Calendar is checked, not trusted. `gcal.watch` notices changes made in Google within about 15 seconds; `gcal.version()` names the calendar as it is now, and every answer made from its events says which version it is of. An open page asks for the version every 30 seconds and loads again whatever is of another (`catchUp` in the calendar's `offline.ts`). A new query that shows events joins by sending `version` and being named in `outdated`; on the server, keep events with `gcal.keep` and pass `put` what `cleared` was before Google was asked.
- Emails in the inbox are read ahead (`modules/mail/frontend/ahead.ts`) with `?ahead=true`, which waits its turn at Gmail. What someone is waiting for goes first, through `gmail_index.first()`.
