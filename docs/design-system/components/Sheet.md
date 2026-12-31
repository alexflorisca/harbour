# Sheet

On phones, dialogs become bottom sheets; on desktop, dialogs from 12% down the screen (`md` and `lg`) or in its middle (the rest). Use `Sheet` (`components/Sheet.tsx`) for every one, core or module; don't write the scrim and panel by hand.

`<Sheet label onClose size="md|card|lg|page|wide|viewer" bare swipeToClose sideways onSubmit>`

- `panel`, 24px top corners on phones and `radius-2xl` on desktop, `shadow-float`, no border, a 36 × 5px grab handle in `line` on phones.
- `size="md"` (448px) for questions and small forms; `size="lg"` (672px) for readers and reviews (an email, archiving review).
- `size="card"` (576px, centred) for one thing to read under its picture: an event.
- `size="page"` (768px, always the same height: 94% of a phone's screen, up to 896px on desktop) for something that has a page of its own: a note, a trip, everything about a name.
- `size="wide"` (1024px, centred) for columns to look over at once: the keyboard shortcuts.
- `size="viewer"` (768px, centred, as tall as the screen allows) for showing a scan, picture or Drive file over the page (a receipt's scan). It has a header row with the file name and a round close button.
- `bare` drops the padding for sheets with their own header row and scrolling list (the recipe picker). Their header row has a `line` divider under it and a round close button.
- On phones, sliding a sheet down closes it (see below). Pass `swipeToClose={false}` while closing would lose something.
- `onSubmit` makes the sheet a form, so Enter submits (New event).
- **One header, `SheetHeader`**: `title`, `detail` (one muted line under it), `before` (a picture or a tick), `actions` (icon buttons) and the X, always last. Don't lay out a title and an X by hand. Two exceptions: an event, whose buttons stand on its picture, and a note, whose title is written in.
- It takes the focus when it opens, unless a box in it does, so a screen reader says its name. Tab goes round inside it, and the focus goes back to what opened it.
- **Every sheet has a visible way out**: the X, or Cancel beside the action on a question or a short form. The X is always the same: 40px on phones, 32px on desktop, `muted`.
- Title in `section-title` (18px semibold). One muted line under it says what happens.
- It slides up over 500ms on the sheet curve on phones and pops in (scale from 0.97, 320ms) on desktop. The scrim (`scrim` utility: black at 30% with a 2px blur) fades in over 280ms. Esc, a tap on the scrim or, on phones, sliding it down closes it. With several open, Esc is for the one on top. Anything else that opens and closes with Esc uses `useEscape` (`lib/useKeydown.ts`), never a listener of its own: each press closes only the newest thing. A box with its own use for Esc calls `preventDefault`. Closing never loses what was typed: an email's half-written answer is there when it's opened again (`halfWritten.ts`). A frame, such as an email's text, gives the keys back after a click with `useKeysBack`.
- It sits at `z-[60]`, above the add button and the drawer. The few things that can be opened from inside a sheet and aren't one (the command palette, Link to, New task, the writing window, the recorder) sit just above, at 61 and 62.

**Closing.** However it's closed, a sheet leaves over 280ms on the sheet curve: down off a phone's screen, or fading and shrinking to 0.97 on desktop, while its scrim clears. Saving or following a link does the same. `sheetHost()` (`lib/leaving.ts`) does it for anything drawn there, once React has let go of it, so a sheet needs no closing state of its own; it can't be tapped or read out while it leaves. Dialogs drawn by hand (New task, the recorder, Link to) are drawn there too.

## Opening something over what's open

What goes with a note, an email, an event, a task or a person opens over it, and closing it leaves the first as it was, scrolled where it was. They stack: a note over a task over an event.

- **Always over the page**: a task, an event, a person, an email, a file, a plant.
- **Over when something is being looked at, or its own page from a list**: a note, a trip, everything about a name. Something is being looked at when a note, a trip, Ask or any sheet is open. From a list, Home or search, a note opens as its page, since that's what was asked for. A name on a task always opens over the page.
- **Leaving is a choice**: those with a page of their own have **Open the page** (`OpenPage`, the arrows pointing outwards) just before the X. Nothing else in a sheet takes anyone away.
- **Back closes the top one.** What is open is kept in the address in the order it was opened, such as `/calendar?event=…&note=…`, so it is there after a reload and in a shared link. Opening something that is already open goes back to it.

In code: use `openInside(href)` (`lib/openLink.ts`) for any address in Harbour, with `true` where a note must open over the page it's on, or `openOver` (`lib/over.ts`). `<Overlays/>` in the shell draws what is open, so a page never draws a task's or a person's sheet itself. A module adds a kind in its `module.ts`: `over` gives the sheet to draw, and `opens` says which addresses lead to it.

## Sliding down to close

Every bottom sheet closes by sliding it down, including the add menu and `ask()`. It's on by default in `Sheet`; a sheet drawn another way uses `useSheetSwipe` (`lib/useSheetSwipe.ts`).

- It works from the header at any time, and from the content when that is scrolled to its top. Otherwise the drag scrolls. Content that is zoomed in keeps its drags too, so then only the header closes it.
- The sheet stays under the finger. Letting go past a quarter of its height (160px at most), or with a flick, slides it off at the finger's speed while the scrim fades; anything less springs back over 280ms on the sheet curve. No haptics.
- It counts as Cancel: nothing is saved, and a question is answered no.
- **Turn it off while closing would lose something** typed, chosen or recorded: a reply or event name, a bank token, unticked emails, tasks heard or scanned but not yet saved, or while something is being saved. The other ways to close still work.
- **The grab handle means it can be slid.** It hides while the sheet can't be, keeping its space so nothing moves. Never draw a handle on something that doesn't slide.
- Not for things that aren't bottom sheets: small centred dialogs (New task, the command palette), menus and popovers, and full-screen views (camera, cook mode, recording, a zoomed page). The microphone recorder's sheet has no handle, since closing it throws the recording away.

## Sliding sideways to act

An open email slides sideways as its row in the list does: right archives it, left asks when to bring it back. Pass `sideways={{ right, left }}` to `Sheet`, each with an icon, a word and what to `run`. It works on any touch screen, at any size.

- **Only where the same thing slides in its list**, and to the same sides. Each action also has a button, since nothing on the sheet says it slides.
- A 48px circle with the action's icon, and its word below, waits in the space the sheet leaves. It turns `accent` and grows once letting go would act: 40% of the sheet's width, between 96 and 180px. A flick acts from 48px.
- An action that finishes with the sheet slides it off that side at the finger's speed. One that asks something more (`stays`) lets the sheet spring back, then opens its menu.
- The finger must go clearly sideways, so a crooked scroll does nothing. Content that scrolls sideways or is zoomed in keeps its drags, and towards a side with no action the sheet doesn't move.
- Off along with `swipeToClose`: never while something is being written.

The command palette shares the look: `radius-2xl`, `panel`, `shadow-float`, no border.

Questions before deleting use `ask()` (`lib/ask.tsx`), which draws the same sheet, handle included, at 384px.
