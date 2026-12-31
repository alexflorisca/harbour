import type { KeyboardEvent } from 'react'
import { letterFor } from './shortcuts'
import { sheetsOpen, takesText } from './useKeydown'

/**
 * Moving about with the arrows, and through a list with J and K. The arrows go to the nearest thing in their direction,
 * whatever it is, so nothing has to be done for them (`arrowRow`). J and K go from row to row: each row's main button
 * (or link) is marked with `row()`, which is also where ↓ starts. In a sheet or a picker they all keep to what's in it.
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

type Box = Pick<DOMRect, 'top' | 'bottom' | 'left' | 'right'>
type Boxed = { getBoundingClientRect(): Box }

/** How far two stretches are apart, or 0 when they overlap. */
const gap = (from: number, to: number, a: number, b: number) => Math.max(0, a - to, from - b)
const within = (a: Box, b: Box) =>
  a.left >= b.left - 1 && a.right <= b.right + 1 && a.top >= b.top - 1 && a.bottom <= b.bottom + 1 && a.right - a.left < b.right - b.left

/**
 * The one an arrow leads to from `from`: the nearest in that direction, keeping to its line or its column.
 * A row that is one big button may have smaller ones on it, such as a star: → goes in to them, and ← back out.
 * With `loose`, ← and → also go to what is higher or lower when nothing is level.
 */
export function toward<T extends Boxed>(way: Way, from: T, all: T[], loose = false): T | null {
  const at = from.getBoundingClientRect()
  const middle = (r: Box) => (r.top + r.bottom) / 2
  const centre = (r: Box) => (r.left + r.right) / 2
  const others = all.filter((el) => el !== from).map((el) => ({ el, r: el.getBoundingClientRect() }))
  const nearest = (some: typeof others, cost: (r: Box) => number) =>
    some.reduce<{ el: T; cost: number } | null>((best, { el, r }) => {
      const c = cost(r)
      return !best || c < best.cost ? { el, cost: c } : best
    }, null)?.el ?? null
  const around = others.filter(({ r }) => within(at, r))
  const apart = others.filter(({ r }) => !within(at, r) && !within(r, at))

  if (way === 'ArrowLeft' || way === 'ArrowRight') {
    const right = way === 'ArrowRight'
    const inner = right
      ? nearest(
          others.filter(({ r }) => within(r, at)),
          (r) => r.left - at.left + (r.top - at.top) * 4,
        )
      : null
    // Cards are gone along first, and what is on one is come to on the way back.
    const card = 'matches' in from && (from as unknown as Element).matches('.row-card')
    if (inner && !card) return inner
    const past = apart.filter(({ r }) =>
      right ? centre(r) > centre(at) && r.left >= centre(at) : centre(r) < centre(at) && r.right <= centre(at),
    )
    const away = (r: Box) => gap(at.left, at.right, r.left, r.right)
    const level = past.filter(({ r }) => (middle(r) > at.top && middle(r) < at.bottom) || (middle(at) > r.top && middle(at) < r.bottom))
    const beside = (some: typeof others) => nearest(some, (r) => away(r) + Math.abs(middle(r) - middle(at)) / 2)
    // Out to the row itself comes before whatever is on the row's other side.
    const row = !right && nearest(around, (r) => (r.right - r.left) * (r.bottom - r.top))
    if (row) return beside(level.filter(({ r }) => within(r, row.getBoundingClientRect()))) ?? row
    return beside(level) ?? inner ?? (loose ? nearest(past, (r) => away(r) + 2 * gap(at.top, at.bottom, r.top, r.bottom)) : null)
  }

  const down = way === 'ArrowDown'
  const past = apart.filter(({ r }) =>
    down ? middle(r) > at.bottom || r.top >= at.bottom - 4 : middle(r) < at.top || r.bottom <= at.top + 4,
  )
  return nearest(past, (r) => {
    // Whichever edge they line up by: both of a list, the right of a column of buttons.
    const askew = Math.min(Math.abs(r.left - at.left), Math.abs(r.right - at.right), Math.abs(centre(r) - centre(at)))
    return gap(at.top, at.bottom, r.top, r.bottom) + 2 * gap(at.left, at.right, r.left, r.right) + Math.min(askew, 200) / 10
  })
}

/** Everything the arrows can stop at: whatever Tab does, and the rows. */
const STOPS = 'a[href], button, input, select, textarea, summary, [tabindex], [contenteditable="true"], [data-row]'
/** The parts of the window, which ← and → cross between: the page, one beside it, the list of notes, the sidebar. */
const PARTS = `${PAGE}, aside, [data-part]`

/** The part something is in. A page beside the page has a bar of its own, which goes with it. */
const partOf = (el: Element | null) => el?.closest('[data-part]') ?? el?.closest(PARTS) ?? null

/** Whether it waits for the pointer before it shows, rather than being on its way in. */
function waits(el: HTMLElement) {
  if (el.checkVisibility?.({ opacityProperty: true }) ?? true) return false
  for (let up: Element | null = el; up; up = up.parentElement) if (getComputedStyle(up).opacity === '0') return !up.getAnimations().length
  return false
}

function isStop(el: HTMLElement) {
  // The sidebar's entries are marked as rows too, for dragging, but what takes the focus is the button in one.
  const takesFocus = el.tabIndex >= 0 || el.matches('[data-row][tabindex]')
  if (!takesFocus || el.matches(':disabled, [role="dialog"], [aria-hidden="true"]') || !seen(el)) return false
  const { width, height } = el.getBoundingClientRect()
  // Files are chosen by a button that stands for their box, which is a dot or can't be seen.
  return width > 3 && height > 3 && (el.checkVisibility?.({ visibilityProperty: true }) ?? true) && !waits(el)
}

const stopsIn = (place: Element) => {
  // Far off the screen there can be thousands, and none is where one press goes.
  const far = 2 * window.innerHeight
  return [...place.querySelectorAll<HTMLElement>(STOPS)].filter((el) => {
    const { top, bottom } = el.getBoundingClientRect()
    return bottom > -far && top < window.innerHeight + far && isStop(el)
  })
}

// A button pressed with the mouse keeps the focus without showing it, so to anyone looking nothing is picked.
let clicked: Element | null = null
if (typeof window !== 'undefined') {
  window.addEventListener('click', (e) => e.detail > 0 && (clicked = document.activeElement), true)
  // Once the focus has gone on from it, coming back by the keys picks it like anything else.
  window.addEventListener('focusin', () => (clicked = null), true)
}

/** The things on one line in the order they're read, for a row with buttons that show once it's picked (`reveals`).
 * They can be under its words, so ← and → go through them all. Null past the ends, and undefined for any other row. */
function alongRow(from: HTMLElement, way: Way): HTMLElement | null | undefined {
  const line = from.closest('.group')
  if (!line?.querySelector('.reveals')) return undefined
  const all = stopsIn(line).map((el) => ({ el, r: el.getBoundingClientRect() }))
  const lineOf = ({ r }: (typeof all)[number]) => Math.min(...all.filter((o) => o.r.bottom > (r.top + r.bottom) / 2).map((o) => o.r.top))
  all.sort((a, b) => lineOf(a) - lineOf(b) || a.r.left - b.r.left)
  return all[all.findIndex((o) => o.el === from) + (way === 'ArrowRight' ? 1 : -1)]?.el ?? null
}

/** The row whose tick this is, or whatever else stands before a row's name. */
function tickOf(el: HTMLElement): HTMLElement | null {
  const name = el.matches('[data-row]') ? null : el.closest('.group, li')?.querySelector<HTMLElement>('[data-row]')
  if (!name || !seen(name) || !(el.compareDocumentPosition(name) & Node.DOCUMENT_POSITION_FOLLOWING) || el.contains(name)) return null
  const { top, bottom } = el.getBoundingClientRect()
  const r = name.getBoundingClientRect()
  return gap(top, bottom, r.top, r.bottom) ? null : name
}

/** What has the focus, when the arrows can go on from it. */
export function onStop(): HTMLElement | null {
  const el = document.activeElement as HTMLElement | null
  if (!el || el === document.body || !el.matches(STOPS) || el.matches('[role="dialog"]')) return null
  // In the sidebar only what opened a page hands the keys to it: a folder opened with the mouse is gone on from.
  const stays = takesText(el) || el.matches('[data-row], aside :is(:not([aria-current]), [aria-expanded])')
  if (el === clicked && !stays) return null
  const over = topmost()
  return over ? (over.contains(el) ? el : null) : el.closest(PARTS) ? el : null
}

/** What scrolls an element up and down. */
function scrollerOf(el: Element | null): HTMLElement | null {
  for (let up = el?.parentElement; up; up = up.parentElement)
    if (up.scrollHeight > up.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(up).overflowY)) return up
  return null
}

/** Puts the focus on something, with the cursor on the side it was come to from. */
function goTo(el: HTMLElement | null | undefined, way: Way): HTMLElement | null {
  if (!focusRow(el)) return null
  const start = way === 'ArrowRight' || way === 'ArrowDown'
  if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
    const at = start && way === 'ArrowRight' ? 0 : el.value.length
    // Boxes for a time or an email have no cursor to place.
    if (el.selectionStart !== null) el.setSelectionRange(at, at)
  } else if (el!.isContentEditable) {
    const range = document.createRange()
    range.selectNodeContents(el!)
    range.collapse(start)
    getSelection()?.removeAllRanges()
    getSelection()?.addRange(range)
  }
  return el!
}

/** Whether an arrow has nothing left to do in a box being typed in, so it can go on to what's beyond. */
export function leavesText(el: HTMLElement, way: Way): boolean {
  const sideways = way === 'ArrowLeft' || way === 'ArrowRight'
  const back = way === 'ArrowLeft' || way === 'ArrowUp'
  if (el instanceof HTMLInputElement) {
    if (['checkbox', 'radio', 'button', 'submit', 'file', 'range', 'color'].includes(el.type)) return !(sideways && el.type === 'range')
    if (!sideways) return true
    if (el.selectionStart === null) return !el.value && !['time', 'date'].includes(el.type)
  }
  if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement)
    return el.selectionStart === el.selectionEnd && el.selectionStart === (back ? 0 : el.value.length)
  if (!el.isContentEditable) return true
  if (sideways) return false
  // In a note, from its very first or last place.
  const selection = getSelection()
  const box = el.closest('[contenteditable="true"]')
  const edge = back ? box?.firstElementChild : box?.lastElementChild
  if (!box || !selection?.isCollapsed || !selection.rangeCount || (edge && !edge.contains(selection.anchorNode))) return false
  const rest = document.createRange()
  rest.selectNodeContents(box)
  if (back) rest.setEnd(selection.anchorNode!, selection.anchorOffset)
  else rest.setStart(selection.anchorNode!, selection.anchorOffset)
  return !rest.toString()
}

/** The part of the window beside this one, at what is chosen in it or else whatever is nearest. */
function acrossFrom(place: Element | null, from: HTMLElement | null, way: Way): HTMLElement | null {
  if (!place || topmost()) return null
  const parts = [...document.querySelectorAll<HTMLElement>(PARTS)].filter((p) => p !== place && partOf(p) === p && seen(p))
  const part = toward(way, place as HTMLElement, parts)
  if (!part) return null
  const stops = stopsIn(part)
  return (
    stops.find((s) => s.matches('[aria-current]:not([aria-current="false"]), [aria-selected="true"]') && inSight(s)) ??
    toward(way, from ?? (place as HTMLElement), stops, true) ??
    stops[0] ??
    null
  )
}

/** What scrolls in a page or a sheet. */
const mainScroller = (place: Element) =>
  [...place.querySelectorAll<HTMLElement>('*')].find(
    (el) => el.scrollHeight > el.clientHeight + 1 && el.clientHeight > 100 && /auto|scroll/.test(getComputedStyle(el).overflowY),
  )

const canScroll = (el: HTMLElement, way: Way) =>
  way === 'ArrowDown' ? el.scrollTop + el.clientHeight < el.scrollHeight - 2 : way === 'ArrowUp' && el.scrollTop > 2

/**
 * Moves the focus the way of an arrow, to the nearest thing that can be used, whatever it is. With nothing picked, ↓
 * starts with what's chosen, or the first row in sight. Null when there is nowhere to go, so the page can scroll. With
 * `level`, only to what is level with it, for a page where ← and → do something else otherwise.
 */
export function arrowRow(way: Way, level = false): HTMLElement | null {
  const from = onStop()
  const place = topmost() ?? partOf(from) ?? partOf(placeOf(null))
  if (!place) return null
  const sideways = way === 'ArrowLeft' || way === 'ArrowRight'
  if (!from) {
    if (sideways) return level ? null : goTo(acrossFrom(place, null, way), way)
    if (way === 'ArrowUp') return null
    // Something to read, such as an email, is scrolled, and its buttons come after its last words.
    const words = place.querySelector<HTMLElement>('[data-reads]')
    if (words) {
      if (canScroll(words, way)) return null
      const end = words.getBoundingClientRect().bottom
      return goTo(
        stopsIn(place).find((s) => inSight(s) && !s.closest('header') && s.getBoundingClientRect().top >= end - 4) ??
          stopsIn(place).find(inSight),
        way,
      )
    }
    const rows = rowsIn(place)
    const seenNow = stopsIn(place).filter(inSight)
    return goTo(
      rows.find((r) => r.matches('[aria-selected="true"]') && inSight(r)) ??
        rows.find(inSight) ??
        seenNow.find((s) => !s.closest('header') && !s.matches('[aria-label="Close"]')) ??
        seenNow[0],
      way,
    )
  }
  const stops = stopsIn(place)
  if (sideways) {
    const along = alongRow(from, way)
    const near = along === undefined ? toward(way, from, stops) : along
    if (near || level) return goTo(near, way)
    return goTo((along === undefined && toward(way, from, stops, true)) || acrossFrom(place, from, way), way)
  }
  if (from.matches(LIST_SEARCH) && way === 'ArrowDown') {
    const first = rowsIn(place).find(inSight)
    if (first) return goTo(first, way)
  }
  // Up and down go from row to row, or from tick to tick, by what's after a row's name: ← and → are for that.
  const lasting = stops.filter((s) => {
    const line = s.closest('.group')
    const name = line?.querySelector('.reveals') && line.querySelector('[data-row]')
    return !name || name.contains(s) || !!(name.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_PRECEDING)
  })
  const { top, bottom, left, right } = from.getBoundingClientRect()
  // Scrolled out of sight, it isn't where anyone is looking, so it goes on from the edge of the screen.
  if (bottom < 0 || top > window.innerHeight) {
    const edge = way === 'ArrowDown' ? 0 : window.innerHeight
    const view = { getBoundingClientRect: () => ({ top: edge, bottom: edge, left, right }) }
    const scroller = scrollerOf(from)
    const shown = lasting.filter((s) => s !== from && inSight(s) && scrollerOf(s) === scroller)
    return goTo(toward<Boxed>(way, view, shown) as HTMLElement | null, way)
  }
  const near = toward(way, from, lasting)
  if (!near) return null
  // Come to from a heading or a box, a row is picked by its name. Only from one tick do they go on to the next.
  const next = tickOf(from) ? near : (tickOf(near) ?? near)
  const words = place.querySelector<HTMLElement>('[data-reads]')
  if (words && canScroll(words, way) && !(words.contains(next) && inSight(next))) return null
  const to = next.getBoundingClientRect()
  // Past a long stretch of words, which are scrolled through first.
  const unseen = to.top >= window.innerHeight || to.bottom <= 0
  return unseen && gap(top, bottom, to.top, to.bottom) > window.innerHeight / 2 ? null : goTo(next, way)
}

/** Scrolls what is open when the arrows have nowhere to go and the browser wouldn't, the focus being outside what scrolls. */
export function arrowScroll(way: Way): boolean {
  if (way === 'ArrowLeft' || way === 'ArrowRight') return false
  const from = onStop()
  const place = topmost() ?? partOf(from) ?? partOf(placeOf(null))
  const own = scrollerOf(document.activeElement)
  if (!place || (own && place.contains(own))) return false
  const scrolls = mainScroller(place)
  scrolls?.scrollBy({ top: way === 'ArrowDown' ? 60 : -60 })
  return !!scrolls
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
  const next = all[to]
  // Past either end it's left to go on to what is beside them.
  if (!next) return
  e.preventDefault()
  e.stopPropagation()
  next.focus()
  go?.(next)
}
