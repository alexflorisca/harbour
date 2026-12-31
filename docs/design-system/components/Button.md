# Button

Buttons with words come from a utility in `index.css`; don't write out the colours and padding. Use one primary per screen or sheet.

- **Primary, `btn-primary`**: `accent` fill with the top highlight (`btn-accent`, also on round icon buttons: gradient to `accent`, inset white line). The one action the screen is for: New note, Save, Start cooking, Connect.
- **Soft, `btn-soft`**: `raised` fill, `ink` text. Beside a primary, or something small to do with what's above it: Reply later, Archive, Choose photos. A row of them ends in a round one with just … when there is more to do (`MoreMenu` with `soft`).
- **Outline, `btn-outline`**: a `line` border, `ink` text. A neutral choice standing on its own.
- **Text, `btn-text`**: no fill, `muted` text, lifting to `raised` on hover. Cancel, always just before the primary, and quiet actions at a sheet's foot. Header actions are `HeaderButton` (see PageHeader).

Two special cases:

- **Destructive, `btn-danger`**: `danger` text on `danger-soft`, never a solid red button. Only in `ask()` sheets and item menus.
- **Fix it, `btn-fix`** (Reconnect, Turn on the Gmail API): a small `panel` pill with `accent` text and `shadow-card`, inside an `accent-soft` notice. Something needing attention is not an error, so it is never red.

Primary buttons brighten 6% on hover and settle to 0.97 when pressed, on the spring curve. Small icon buttons use the `press` utility (0.94).

Every button with words is a pill: `radius-full`, 8px × 16px padding (add `btn-small` for 6px × 12px and 12px text, inside a row), with `press`. Never `rounded-lg`, apart from the sidebar's New note. Icons sit 6px before the label at 14–18px. A working button swaps its icon for a spinning `Loader2` at the same size; that is the only place a spinner appears, apart from a refresh icon turning while it syncs.
