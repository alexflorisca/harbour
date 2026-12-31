# Chip

Chips show a fact, or are a small thing to pick or do.

- **A fact**: `raised` fill, `radius-full`, 13px. Label in `muted`, value in `ink` semibold, an optional 14px `faint` icon. Used for recipe facts and a receipt's order number.
- **`pill`** (`index.css`): a small thing to pick from a few (a time of day, how often, a category), or a small thing to do in a row (Undo, Move back). `raised`, 13px on phones and 12px on desktop. The one picked has `aria-pressed`, which gives it `accent` on `accent-soft`.
- **`pill-filter`** (`index.css`): the same, for narrowing what a page lists: the lists on Tasks, the places in search. It stands on the page, so it has a `line` border, `accent` when picked.

Two or three choices where exactly one always holds, and which fit side by side, are a segmented control (`Tabs`) instead.

## A number to change

`Stepper` (components/Stepper.tsx) is − and + either side of a small number: days a week, how often to check a plant, servings of a planned meal. Say what it counts with `of`, for its buttons' names.
