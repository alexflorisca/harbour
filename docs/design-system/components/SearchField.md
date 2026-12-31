# Search

There is one search, and it opens from every page: the magnifier at the right end of every header (`SearchButton`, which `PageHeader` adds by itself), `⌘K`, or the sidebar's button. Pages don't have search boxes of their own.

`CommandPalette` (`components/CommandPalette.tsx`) knows the page it was opened from:

- **This page first.** What matches on that page is the first group, headed with the page's name. Everything else follows under “Everywhere else”, and nothing is listed twice. With nothing typed, the page's group offers a few likely things.
- **Pills** narrow it to one kind: Everything, the page's own kind, then the rest. The placeholder follows the pill.
- **Nothing here** says so in the page's group (“Nothing here matches.”) and still lists what was found elsewhere. Where typing something new makes sense, it is offered (“Add “polish boots” as a task”).
- **The journal is private.** Its entries are searched only from its own page, while it is shown, and what is typed there isn't kept as a recent search.
- **Phones**: the search fills the screen, with a back arrow, and Back closes it. No row is highlighted, since there is no Enter key to say which opens. **Desktop**: a dialog, with the first result highlighted. Results come one kind after another, and the first one shown is highlighted again as they do, until the arrows or the pointer move the highlight.
- **Keys**: until ↓ the cursor is in the box, and the row Enter opens is only outlined (`data-typing`). ↓ lights the first result, and ↑ from it goes back to the box. ← and → change the kind from a result, or from either end of the words, and go on doing so until something else is pressed. ← in something opened over the page from a result goes back to the search as it was: words, kind, row and scroll (`lib/searchReturn.ts`).
- **Preview** (desktop, `palette/Preview.tsx`): beside the results, what the highlighted one is. A note or email shows its text; a contact, how to reach them, each with a `CopyButton`, and the next few things with them; anything else, its row in full.

A kind of thing becomes searchable by declaring a `SearchPlace` (`src/module.ts`): core ones are in `lib/searchPlaces.ts`, a module's in its `search`.

## Fields

Search fields are filled, not outlined.

`raised` fill, no border on phones, `radius-xl`, a 16px search icon in `faint`, 15px text. On desktop the field gains a `line` border and an `accent` border on focus. The global focus ring is suppressed because the field shows its own state.

The placeholder names what the field searches: "Search Tasks" with the Tasks pill chosen, "Search Recipes" above the Recipes notebook's list on desktop, "Search transactions". "Search everything" is only for a field that finds every kind of thing in Harbour. A field for picking one thing says "Find a recipe", "Find your bank".
