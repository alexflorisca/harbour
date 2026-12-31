# Harbour for Raycast

Add to your Harbour, search it, ask it and see your day, from [Raycast](https://raycast.com) on a Mac.

| Command | What it does |
| --- | --- |
| **Quick Add** | Say what you want in your own words ("lunch with Sam on Friday at 1"). It shows what it will save first |
| **Add Task** | One line, with its day, time and list: "call the dentist tomorrow 3pm #home" |
| **Add to Shopping List** | One thing, or several with commas between them |
| **New Note** | In Markdown, with a notebook and tags |
| **Save Web Page** | The page in your browser, with [Raycast's browser extension](https://www.raycast.com/browser-extension), or the address on the clipboard |
| **Save Selected Text**, **Save Selected Files** | From any app, and from Finder |
| **Write in Journal** | An entry for today or another day |
| **Search Harbour** | Notes, emails, files, events, tasks and people |
| **Ask Harbour** | An answer, with what it was read from |
| **Today** | What's on, what there is to do, and habits, to tick off |
| **Tasks**, **Shopping List** | Tick off, move, edit, and type to add. A task shows who to ring and the emails that go with it |
| **Calendar** | The next four weeks. ⌘J joins a call |
| **Contacts** | Ring, write, and see what goes with someone |
| **Email** | Your sorted inbox: open, and archive with ⇧⌘A |
| **Habits**, **Open Harbour** | Tick a habit, or go to a page |
| **Next Up in Menu Bar** | The next event and today's tasks. Run it once to put it there |

**Quick Add**, **Ask**, **Search** and **Add Task** also work as [fallback commands](https://manual.raycast.com/fallback-commands): type anything into Raycast and send it to Harbour.

## Install

You need Raycast and [Node](https://nodejs.org) 22.22 or later.

```bash
git clone https://github.com/alexflorisca/harbour
cd harbour/extension/raycast
npm install
npm run dev
```

Once Raycast shows the commands you can stop it with Ctrl+C: they stay. After an update, pull and run `npm run dev` again.

The first command you run asks for two things, both in Harbour's **Settings → Connections → Raycast**:

- **Harbour Address**, where you open Harbour.
- **Key**. Choose **Make a key** and copy it; it's shown only once. A Harbour with no sign-in needs none.

## What a key can do

Read, search, add, change a task, tick things off, and archive an email. It can't delete anything, send an email, read your journal, open Money (though a search can find a payment), or change settings: `backend/app/app_keys.py` lists every request it may make, and the server refuses the rest. Remove a key in the same settings and it stops working at once.

Raycast keeps the key in its encrypted storage. To open at once, the extension keeps the last tasks, events, habits, contacts and notebooks it showed on your Mac. It doesn't keep emails, journal entries, or what you searched for or asked. Requests go to your Harbour and nowhere else.

## Working on it

`npm run lint` and `npm test`. A new request has to be added to `MAY` in `backend/app/app_keys.py` as well.
