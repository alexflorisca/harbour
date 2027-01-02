# Tile

The icon view of a list: each item as a card, a picture on top and its title and date below. Lists that hold many things (note lists, the library, Drive folders, notebooks) offer a list/icon switch in the header (`ViewToggle`, choice kept per kind of page by `lib/layout.ts`).

The card is `panel` with a `line`/70% border and `radius-xl`; hover adds `shadow-card`, and the open or ticked item has an `accent`/35% border. The picture is 4:3: the item's thumbnail, else the start of its text in 11px `muted` on `bg`, else its glyph in `faint`. Title in `body-medium` (one line), meta in `2xs` `faint`. In selection mode a tick box sits top left; a pinned item shows the accent pin top right. Folders are a large accent folder glyph with the name and count, no card.

Tiles fill a CSS grid of `auto-fill` columns at least 8.5rem wide (two abreast in the 340px list column); on desktop with nothing open the list fills the page and tiles are at least 11rem.

**Photo tiles** are for a module's notebook of things known by how they look (`photos: true` in its `listHeaders`: recipes). They open as tiles until someone picks a list, kept apart from the choice for other lists. The card is `radius-2xl` with `shadow-card` and no border, the picture is cropped from its middle, and only the title sits under it, over up to two lines.

**A notebook** shows a `Cover`: a drawing of what its title is about, on a view of the harbour whose light and hills come from its name. It can be changed to another drawing or a photo of your own. The … button on a tile is `panel`/75% with a blur, so it reads on any picture.

Receipts on the Receipts notebook are paper slips in the icon view too: see ListRow.
