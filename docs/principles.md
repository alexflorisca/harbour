# Principles and goals

What Harbour is for, and how it should look, behave and be built. Read it before starting work, or before proposing a feature. The details of colour, type, shared parts and motion are in the [style guide](design-system/README.md).

These are the maintainer's choices. If the maintainer asks for something that goes against a line here, do what they ask and update the line.

## What Harbour is for

- **Your information works for you, joined up and easy to find.** This is the purpose, and what sets Harbour apart. What someone puts in once turns up wherever it's useful: a booking email becomes a trip, a meeting becomes tasks, a payment finds its receipt. Before adding something, ask what it should connect to and where someone would come across it without looking.
- **A calm place to organise a life.** It started with notes and now covers tasks, calendar, habits, money, email and more.
- **Quick to find, quick to record.** The main goal is getting to the right information fast, and writing things down fast and accurately. What goes together shows together: opening one thing leads to what's related, a few of each. What it leads to opens on top, easy to close, so nobody is taken away from what they were looking at unless they choose to be.
- **Everything can be found.** Anything created in the app or brought in from a connected service can be searched and used by Ask. Keep improving how accurate the answers are. The one exception is the journal, which is searched only from its own page.
- **Search is always in the same place.** The same magnifier in the same corner of every page, finding that page's things first and then everything else.
- **The journal is private.** Its entries never turn up, or are counted, anywhere outside its own page, and they're hidden there until shown. The page then stays shown or hidden, as it was last left. An AI reads them only when asked to look for patterns.
- **Private details stay on the computer.** Passwords, keys, bank, card and identity details are never sent to an AI or an agent. Anything new that sends text out goes through `backend/app/private.py`; see [privacy.md](privacy.md).
- **For anyone.** Harbour is open source, and one server can hold a library each for friends who join by invite. Libraries are private, except for task lists someone chooses to share. Build general solutions and never tune anything to one person's library, inbox or bank. Use real cases as test examples only.
- **No need to switch apps.** Calendar, email and files should be as easy to deal with here as in Google Calendar, Gmail and Google Drive: opened, changed, moved, answered and deleted. A link out is for what only the other app can do. Google Docs, Sheets and Slides are the exception: they are written and read in Google's own apps.
- **Cheap to run, able to grow.** Costs should start close to nothing. A server can move to another machine, so never hard-code its address.

## How it should feel

- **Calm, friendly, simple.** This comes before showing more or doing more. When unsure, take something away.
- **Only what matters now, then a way to the rest.** A screen isn't a report on everything the app knows. Home especially: no cards, counts or badges, and no Money or Email.
- **For every way of using it.** Harbour keeps to the web's accessibility guidelines (WCAG 2.2, level AA): it works from the keyboard and with a screen reader, and its words are easy to read.
- **Beautiful, but never at the cost of ease.** Be creative with the design. Decoration has to be subtle and earn its place, and it never gets in the way of using the app.
- **Pictures are about what's on the page.** Money shows money, a recipe shows its own photo, a plant a drawing of its kind, a notebook a drawing of what its title is about. A pretty picture of something else doesn't belong.
- **One app.** Every module shares the same patterns, colours, icons and animations. Something that looks or moves differently from the rest is a bug.
- **Movement is slick and gentle.** Gestures follow the finger, and actions finish with a small, calm animation. Haptics are only for adding things.
- **Works for busy and quiet lives.** Check a design with a lot of data, a little and none.

## How it should behave

- **What it is matters, not how it was captured.** Everything is a note, and any note can hold text, scans, recordings and files.
- **Say or type it anywhere.** Quick add and Ask both take something to save and something to find out, and both show what they will save first. A first name alone means whoever the person is in touch with most.
- **Do the work for people.** Automate what you can and keep setup to the fewest steps. Say plainly what is happening in the background and how long it will take, without getting in the way.
- **But don't add clutter or guess at intentions.** Notes never create tasks by themselves, and summaries are made only when asked for. Events are not tasks: they aren't ticked, and they go once they've passed.
- **Instant, especially on a phone.** Open from what's on the device, show a change straight away, and put it back if it fails. The main things work offline.
- **Keep up with changes.** When an event is cancelled or a booking moves, everything that relies on it should notice.
- **Let people see and undo.** Show what a bulk action will touch before it runs. One notification updates instead of several stacking up.
- **Easy in, easy out.** Edit things where they are shown. Pop-ups close with Esc, an X, or a swipe down on a phone, without losing what was typed.
- **Google data changes only when the person asks.** Emails, events and Drive files are theirs, and keeping them intact comes before any feature. Change only what was asked for, and say what that is. Work in the background, retries, undo and clean-up never go beyond it, and when it isn't certain what was meant, nothing changes.
- **People choose.** Modules, sidebar, connected accounts and AI provider are all optional or swappable. Use only what someone has turned on.
- **Say when something is broken.** If a service is signed out or failing, tell the person and offer another way.

## How to build it

- **Work as a principal engineer would.** Simple code, clear structure, shared parts instead of copies. A refactor changes no behaviour.
- **Fix the kind of problem, not the one example.** Then test it on that example and on many other real ones.
- **Test quality over quantity.** Cover what would hurt most if it broke.
- **Speed, security and robustness are part of the work.** A nice extra isn't worth it if it slows the app down.
- **Learn from the best apps.** For a new feature, look at how others do it and take the useful parts, in Harbour's own style.
- **Be careful with people's data.** Check exactly what a clean-up will remove before running it, and make it possible to undo.
- **Keep the documents current.** Update the style guide with any change to the interface, and this page when a goal changes.
- **Keep going.** Make sensible choices, commit often, merge when ready, and report briefly.
