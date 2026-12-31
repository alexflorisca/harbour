# DatePicker

Every date in the app is picked with it, never the browser's own: `DateField` (`components/DateField.tsx`) is the button for a form. Times still use the device's picker.

`frontend/src/components/DatePicker.tsx`. Use it instead of the browser's own date picker (`<input type="date">`), which ignores the theme and is small.

- A `popover` (with `animate-pop`) opened under the control that was clicked, kept on screen (it opens above when there's no room below). Esc or a click outside closes it. The arrows go by day, Page Up and Page Down by month, and ⌫ clears the date where there's a clear button.
- Laid out like the Calendar's month view: Monday first, single-letter weekday labels, six weeks of rounded `rounded-xl` square day tiles on `bg-raised/70`. Days outside the month are `text-faint` with no fill.
- Today is outlined and bold; the chosen day is filled `bg-accent` with white text. Hover is `accent-soft`.
- Footer: a Today button on the left, and an optional clear button (`clearLabel`) on the right when a date is set.
- Props: `anchor` (the clicked element), `value` (ISO date or `''`), `onPick(iso)`, `onClose`, `clearLabel?`.

Used by receipts (purchase date, Return by, Warranty until).
