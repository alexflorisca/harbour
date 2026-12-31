# Page header

Every page opens with `PageHeader` (`components/PageHeader.tsx`): core pages and module pages alike, so titles, icons, spacing and the hairline match everywhere.

`<PageHeader title icon ground="panel|bg" hairline beside actions>{second row}</PageHeader>`

- **Phones**: the menu button, then the title as an iOS large title (`page-title`: 26px bold, −0.025em). The hairline under the header appears only once content scrolls beneath it: pass `hairline` from `useScrolledHairline()` and its `onScroll` to the scrolling body.
- **Desktop**: the page's icon in `accent` at 16px (the same icon as its sidebar link), then the title at 18px semibold, with the hairline always on.
- **Ground**: `panel` for list pages (Tasks, Contacts, Tidy up, notebooks), `bg` for pages of cards (Money, Email, Habits, Calendar, Plants, meal plan, shopping list). On `bg` pages the header is `panel` on desktop.
- **Over a picture** (`clear`): on a wide window with a harbour behind the page (`useBackdrop`), the header has no ground and no hairline, so the picture shows through.
- **Beside the title** (`beside`): a `HeaderPicker`, when one choice narrows everything on the page (Email's accounts).
- **Actions** sit on the right and are quiet: `HeaderButton`, never a filled accent button. A page's one primary action lives in its content or on the add button. The exceptions are New email on desktop (`primary`), and a confirm that only appears after choosing things (“Organise 3”), which is a small accent pill.
- **Search** is always the last action, in the same corner on every page. `PageHeader` puts it there, so pages never add their own ([Search](SearchField.md)).
- **Second row** (children): segmented tabs, a week stepper. 12px below the title row.

## HeaderPicker

`<HeaderPicker label options current onPick />` (`components/HeaderPicker.tsx`)

A 32px `raised` pill naming the current choice in 14px medium `muted`, with a 14px chevron that turns over while open. It opens a `popover` menu under it, the current choice marked with an `accent` check. Long names truncate; the title never does. Use it rather than a row of tabs when the choice is set once and left alone.

## HeaderButton

`<HeaderButton icon label? busy? active? compact? primary? />`

32px tall, `radius-full`, `muted` text on no fill that lifts to `raised` and `ink` on hover, with `press`. With a label it is a pill (14px icon, 12px medium label, 12px padding); without, a 32px round icon button with a 16px icon, 20px on phones to match the menu and search beside it (give it a `title`). `busy` spins the icon (refresh, sync); `active` turns it `accent` (a panel that is open); `compact` hides the label on narrow phones.

**Ways back**: a page that belongs to another (a trip to Trips, Trips to Calendar, Waiting to Email) opens with a `BackLink` above its content.

Week and day steppers inside a header use the same 32px round buttons with 16px chevrons.
