import type { KeyboardEvent } from 'react'
import { letterFor } from './shortcuts'
import { sheetsOpen } from './useKeydown'

/**
 * Moving through a list with the arrows, or J and K. Each row's main button (or link) is marked with `row()`; the keys
 * move the focus between them, so Enter opens the one that has it. In a sheet or a picker they move through its rows,
 * and otherwise through the page's. Rows side by side, as in a grid of pictures, are moved between as they look.
 */

const seen = (el: HTMLElement) => !el.closest('[inert]') && el.getClientRects().length > 0

/** What is over the page and has the keys: the sheet, picker or menu opened last. */
export const topmost = (what = '[role="dialog"], [role="alertdialog"]') =>
  [...document.querySelectorAll<HTMLElement>(what)].findLast((el) => !el.closest('[inert]')) ?? null

/** A page. The list fills it when shown as pictures, with no `main` in sight. */
const PAGE = 'main, [data-page]'

/** The row with the focus, if one has it. The sidebar's entries, which are marked too for dragging, aren't rows. */
export function onRow(): HTMLElement | null {
  const row = (document.activeElement as HTMLElement | null)?.closest<HTMLElement>('[data-row]')
  if (!row?.closest(`${PAGE}, [role="dialog"]`)) return null
  // The page's row keeps the focus while something is open over it.
  const over = topmost()
  return !over || over.contains(row) ? row : null
}

/** Where the rows are: what's open over the page, or the page `from` is on, or the one being looked at. */
const placeOf = (from: HTMLElement | null) =>
  topmost() ?? from?.closest(PAGE) ?? [...document.querySelectorAll<HTMLElement>(PAGE)].find(seen) ?? null

const rowsIn = (place: Element | null) => (place ? [...place.querySelectorAll<HTMLElement>('[data-row]')].filter(seen) : [])

const rowOf = (id: string) => [...document.querySelectorAll<HTMLElement>('[data-row]')].find((r) => r.dataset.row === id && seen(r)) ?? null

function focusRow(row: HTMLElement | undefined | null): HTMLElement | null {
  if (!row) return null
  row.focus({ preventScroll: true })
  row.scrollIntoView({ block: 'nearest' })
  return row
}

/** Whether a row can be seen without scrolling. */
function inSight(row: HTMLElement) {
  const { top, bottom } = row.getBoundingClientRect()
  return top >= 0 && bottom <= window.innerHeight
}

/** Moves the focus a row down or up, starting with the first row in sight, and gives the row it went to. Null when there is nowhere to go. */
export function stepRow(by: 1 | -1, from = onRow()): HTMLElement | null {
  const rows = rowsIn(placeOf(from))
  return focusRow(from ? rows[rows.indexOf(from) + by] : (rows.find((r) => r.getBoundingClientRect().top >= 0) ?? rows[0]))
}

export type Way = 'ArrowDown' | 'ArrowUp' | 'ArrowLeft' | 'ArrowRight'
export const isArrow = (key: string): key is Way => /^Arrow(Down|Up|Left|Right)$/.test(key)

/** The one an arrow leads to from `from`: the nearest in that direction, keeping to its line or its column. */
export function toward<T extends { getBoundingClientRect(): Pick<DOMRect, 'top' | 'bottom' | 'left' | 'right'> }>(
  way: Way,
  from: T,
  all: T[],
): T | null {
  const at = from.getBoundingClientRect()
  const middle = (r: { top: number; bottom: number }) => (r.top + r.bottom) / 2
  const centre = (r: { left: number; right: number }) => (r.left + r.right) / 2
  const others = all.filter((el) => el !== from).map((el) => ({ el, r: el.getBoundingClientRect() }))
  if (way === 'ArrowLeft' || way === 'ArrowRight') {
    const sign = way === 'ArrowRight' ? 1 : -1
    const beside = others.filter(
      ({ r }) =>
        (centre(r) - centre(at)) * sign > 0 &&
        middle(r) > at.top &&
        middle(r) < at.bottom &&
        (sign > 0 ? r.left >= centre(at) : r.right <= centre(at)),
    )
    return beside.sort((a, b) => (centre(a.r) - centre(b.r)) * sign)[0]?.el ?? null
  }
  const sign = way === 'ArrowDown' ? 1 : -1
  const past = others.filter(({ r }) => (sign > 0 ? middle(r) > at.bottom : middle(r) < at.top))
  if (!past.length) return null
  // The next line is whatever comes first that way, with everything that sits level with it.
  const first = past.reduce((a, b) => ((middle(b.r) - middle(a.r)) * sign < 0 ? b : a)).r
  const line = past.filter(({ r }) => middle(r) >= first.top && middle(r) <= first.bottom)
  return line.sort((a, b) => Math.abs(centre(a.r) - centre(at)) - Math.abs(centre(b.r) - centre(at)))[0].el
}

/** Moves the focus the way of an arrow. ↓ starts with the first row in sight, and ↑ from the first goes back to the
 * box that searches the list, if it has one. Null when there is nowhere to go, so the page can scroll. */
export function arrowRow(way: Way): HTMLElement | null {
  const from = onRow()
  const place = placeOf(from)
  const rows = rowsIn(place)
  // It starts on what is chosen already, such as a day. Something to read, such as an email, is scrolled.
  if (!from)
    return way === 'ArrowDown' && !place?.matches('[data-reads]')
      ? focusRow(rows.find((r) => r.matches('[aria-selected="true"]') && inSight(r)) ?? rows.find(inSight))
      : null
  const next = toward(way, from, rows)
  if (next || way !== 'ArrowUp') return focusRow(next)
  const box = place?.querySelector<HTMLInputElement>(LIST_SEARCH)
  box?.focus()
  return box ?? null
}

/** Moves up or down the menu that is open, starting at its first choice. */
export function arrowMenu(way: Way): HTMLElement | null {
  const choices = [...(topmost('[role="menu"]')?.querySelectorAll<HTMLElement>('button, a[href]') ?? [])]
  const at = choices.indexOf(document.activeElement as HTMLElement)
  if (!choices.length || way === 'ArrowLeft' || way === 'ArrowRight') return null
  const next = choices.at(at < 0 && way === 'ArrowUp' ? -1 : (at + (way === 'ArrowDown' ? 1 : -1)) % choices.length)!
  next.focus()
  return next
}

/** A box that searches the list under it: ↓ goes from it to the list, and `/` to it. */
export const LIST_SEARCH = 'input[data-list-search]'

/** The row after or before this one on its own page, whatever is open over that, given the focus. */
function beside(row: HTMLElement, by: 1 | -1) {
  const rows = rowsIn(row.closest(`${PAGE}, [role="dialog"]`))
  return focusRow(rows[rows.indexOf(row) + by])
}

/** Moves on to a neighbour before a row goes, so J and K carry on from there: the row named, or the one with the focus. */
export function leaveRow(id?: string) {
  const row = id ? rowOf(id) : onRow()
  if (row) void (beside(row, 1) ?? beside(row, -1))
}

/** The id of the row after or before this one, which gets the focus. */
export function neighbour(id: string, by: 1 | -1): string | null {
  const row = rowOf(id)
  return (row && beside(row, by)?.dataset.row) || null
}

/** Marks a row's main button for the arrows, J and K. `keys` are letters that act on the row while it has the
 * focus, from LISTS (lib/shortcuts.ts). */
export const row = (keys: Record<string, (row: HTMLElement) => void> = {}, id = '') => ({
  'data-row': id,
  onKeyDown: (e: KeyboardEvent<HTMLElement>) => {
    if (e.target !== e.currentTarget || e.repeat) return
    if (sheetsOpen() && !topmost()?.contains(e.currentTarget)) return
    // Enter works by itself on a button or a link.
    const letter = letterFor(e.nativeEvent, 'lists', Object.keys(keys))
    const run = letter
      ? keys[letter]
      : e.key === 'Enter' && !e.metaKey && !e.ctrlKey && !e.altKey && !e.shiftKey && !e.currentTarget.matches('button, a')
        ? (el: HTMLElement) => el.click()
        : null
    if (!run) return
    e.preventDefault()
    run(e.currentTarget)
  },
})

/** For a line of buttons that belong together, such as tabs: ← and → go to the one beside, and Home and End to the ends. */
export function alongLine(e: KeyboardEvent<HTMLElement>, go?: (el: HTMLElement) => void) {
  if (e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return
  const all = [...e.currentTarget.querySelectorAll<HTMLElement>('button:not(:disabled), a[href]')]
  const at = all.indexOf(e.target as HTMLElement)
  const to = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: all.length - 1 }[e.key]
  if (at < 0 || to === undefined) return
  e.preventDefault()
  e.stopPropagation()
  const next = all[to]
  if (!next) return
  next.focus()
  go?.(next)
}
