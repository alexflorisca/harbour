// Where the list of names opens, given what is being typed and how much of the page can be seen.

/** Where a name is being typed: the line it is on, from its @ to the cursor. */
export interface Written {
  left: number
  right: number
  top: number
  bottom: number
  /** Whether more words follow the cursor, which a list beside it would cover. */
  followed: boolean
}

/** The list as it would like to be: its full height, that of a row, and what is above the first one. */
export interface Wanted {
  height: number
  row: number
  edge: number
}

export interface Place {
  left: number
  top: number
  width: number
  height: number
}

const WIDTH = 288
/** Any narrower and names are cut too short to tell apart. */
const NARROWEST = 220
/** How far the list stays from the edges of what can be seen. */
const MARGIN = 8
const GAP = 6
/** The list moves along this much at a time, rather than with every letter. */
const STRIDE = 48
/** With fewer rows than this below the line, the list moves up to show them. */
const FEWEST = 3.5

/** Beside the name, with the first choice level with it, growing down. Without the width for that, under the line, or
 * over it when there is more room there. A list that doesn't fit is cut half way through a row, to show it scrolls. */
export function placeList(at: Written, want: Wanted, seen: { top: number; bottom: number; width: number }): Place {
  const top = seen.top + MARGIN
  const bottom = seen.bottom - MARGIN
  const cut = (room: number) => {
    if (want.height <= room) return want.height
    const rows = Math.max(1, Math.floor((room - 2 * want.edge) / want.row - 0.5) + 0.5)
    return Math.min(room, 2 * want.edge + rows * want.row)
  }

  const beside = at.left + Math.ceil((at.right + 2 * GAP - at.left) / STRIDE) * STRIDE
  const width = Math.min(WIDTH, seen.width - MARGIN - beside)
  if (width >= NARROWEST && !at.followed) {
    const level = (at.top + at.bottom - want.row) / 2 - want.edge
    const fewest = Math.min(want.height, 2 * want.edge + FEWEST * want.row)
    const start = Math.max(top, Math.min(level, bottom - fewest))
    return { left: beside, top: start, width, height: cut(bottom - start) }
  }

  const under = bottom - at.bottom - GAP
  const over = at.top - GAP - top
  const down = under >= want.height || under >= over
  const height = cut(Math.max(0, down ? under : over))
  const across = Math.min(WIDTH, seen.width - 2 * MARGIN)
  return {
    left: Math.max(MARGIN, Math.min(at.left, seen.width - across - MARGIN)),
    top: down ? at.bottom + GAP : at.top - GAP - height,
    width: across,
    height,
  }
}
