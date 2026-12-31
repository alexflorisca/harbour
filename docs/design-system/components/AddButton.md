# AddButton

The + floats bottom-right on phones (`components/AddMenu.tsx`) and adds **what the page is about**. Everything else is in one sheet, the same on every page.

- On a page with its own thing to add it is a pill, 44px high, with 15px text: + and one word (“Event”, “Task”, “Habit”), a hairline of white at 25%, then an arrow that opens the sheet. Tapping the word adds that thing at once.
- On Home, and pages with nothing of their own, it is a 44px circle that opens the sheet.
- `accent` with the primary highlight, `shadow-lift`, 16px from the edges plus the safe-area inset. On press the word settles to 0.95 and the arrow or circle to 0.9.
- A page says what it adds with `useAddHere('Event', run)` (`lib/addHere.ts`), passing null while it can't. It returns whether the + is showing it, and the page then leaves the same button out of its header. On a computer nothing floats, so the header keeps it. In a Google Drive folder it uploads to that folder. Lists of notes, and notebooks a module makes notes for, are handled by the shell.
- It goes away while several things are being chosen in a list, since it would cover some of them, and while something is being typed (`lib/useTyping.ts`), when it would sit just above the keyboard and get pressed instead of Save.
- Toasts sit to its left, as tall as it is and level with its bottom edge; longer ones grow upwards. While one shows, the pill folds to a plain + (still adding the same thing), so there's room for the words at every text size. The offline notice does the same.

## The sheet

1. A row of tiles for what's added most: Note, Task, Journal (a module's `addLinks`) and Quick add (`PlusStar`), the one in `accent`.
2. **Scan**, one `raised` panel for anything on paper or in a file: Camera, Photos, Files. In a narrow window on a computer, which has no camera to point at a page, it is **Upload**, without Camera (`lib/useHasCamera.ts`). Never a separate entry for a kind of page; Harbour works out what it is, except that a picture or PDF added while on Receipts is always a receipt.
3. The rest, in `muted`: New recipe (a module's `newKinds`), Record meeting.

It only adds things, so Ask isn't in it. It slides down to close like any other sheet. New emails, events and plants stay on their own pages.

On a computer the same choices, in the same order, are in a menu, with Upload in place of Scan: from the arrow beside New note (New receipt on Receipts, New recipe on Recipes), or from the + when the sidebar is icons.

## A page that is a to-do list

`FoundTasks` shows the tasks found, ticked, beside a small picture of the page: untick or reword any, then one button adds them. “Keep it as a note instead” adds nothing. Once added, the page goes to the trash, with “Keep the page too” in the toast. On other notes with things to do there is only a line on the note, “2 things to do on this page”, with Add. Nothing is ever added without a tap.
