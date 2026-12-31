# EmptyState

An empty state says what goes here and how to start. Use the `EmptyState` component, with `scene` for a page's own first or finished moment and `icon` for the quieter ones. The scenes are in `Scene.tsx`: `list` (every task ticked), `letter` (email), `beam` (Ask), `sill` (plants), `island` (habits), `coins` (money), `page` (nothing open yet), `receipt` (nothing open on Receipts), `diary` (the journal, hidden), `luggage` (trips), `people` (contacts) and `mist` (can't be reached).

A `Scene`, or a 48px `accent-soft` tile with a 22px `accent` icon, one bold 16px line in `ink`, one or two lines in `muted` at most 320px wide, and at most one action below (the pill primary button; on Receipts, New receipt stands beside it as `btn-soft`, since there are two ways to start). It eases in with the enter animation and sits 12vh below the header on full pages (7vh with a scene).

A search that finds nothing is quieter: no tile, one `muted` line, always “Nothing matches “query”” (`NoMatches`). Small inline empties inside a card or the sidebar are one `muted` line (“Nothing due today”, “Nothing pinned yet”).

What to do next is a button (`action`), never a link inside the sentence. A page that needs an AI uses `ChooseAi`. An empty list hides its Sort and icon view buttons, which would do nothing.
