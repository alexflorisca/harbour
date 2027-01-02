
# ListRow

A list row shows one item: title, two-line preview, and a meta line.

On phones rows are full-bleed on `panel`, 14px vertical padding, separated by `line` at 60%. On desktop they are `radius-xl` blocks on `bg` with no dividers; hover fills `panel`/70%, and the open item is `panel` with an `accent`/35% border and `shadow-card` (shown as the third row). Title in `body-medium`, preview in `muted`, meta in `caption` and `faint`.

The meta line leaves out what the whole list shares: the notebook being looked at, and any tag that everything in it has. An icon stands before the title only when it says something: the item's own emoji, an email or a Drive file.

**A receipt** on Receipts is a slip of paper torn off at the foot instead (`ReceiptSlip`, `receipt-slip` in `index.css`): its shop and the day of purchase, up to four things bought with dotted lines to their prices (“and 6 more” after three when there are five or more), then a dashed line and the total. A day to return it by, or the end of its warranty, stands under that in `accent`, only while there's still time. Slips stand 12px apart on `bg`, `panel` in light and a shade above `raised` in dark; the open or ticked one is `accent-soft`. In a search the words it was found by take the place of the items. The icon view has the same slips, narrower, with the day under the name. Elsewhere, such as All items, receipts are ordinary rows.
