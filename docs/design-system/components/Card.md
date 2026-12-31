# Card

A card groups one topic. Use `Card` (`components/Card.tsx`) on pages of cards: Money, Email, Habits, Calendar, Plants, the meal plan.

`panel` on a `bg` ground, `radius-2xl`, `shadow-card` at rest and `shadow-lift` on hover when the card is a link or opens. **No border**: the shadow and the step from `bg` to `panel` separate it. Cards arrive with `animate-enter`.

- **Page cards** (`Card`): title in `card-title` (16px semibold, `accent`), an optional muted hint line under it, an optional quiet action on the right (a `HeaderButton` or a small ghost link). Body in `ink`, secondary lines in `muted`.
- **Settings cards** add a header with a 36px `accent-soft` icon tile and a `line`/70% divider under it.
- **Today** is marked with a thin `ring-1 ring-accent/40`, not a border or a fill.

Inside a card, group rows with `divide-y divide-line/60`. Don't nest cards: a group inside a card is a `raised`/60 tile with `radius-xl`.
