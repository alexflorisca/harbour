import type { KeyboardEvent } from 'react'
import { dialogOpen, plainKey } from './useKeydown'

/**
 * Moving through a page's list with J and K, or the arrows. Each row's main button (or link) is marked with
 * `row()`; the keys move the focus between them, so Enter opens the one that has it.
 */

const seen = (el: HTMLElement) => !el.closest('[inert]') && el.getClientRects().length > 0

/** The row with the focus, if one has it. */
export const onRow = () => (document.activeElement as HTMLElement | null)?.closest<HTMLElement>('[data-row]') ?? null

/** The rows of the page `from` is on, or of the page being looked at. */
function rowsNear(from: HTMLElement | null): HTMLElement[] {
  const page = from?.closest('main') ?? [...document.querySelectorAll('main')].find(seen)
  return page ? [...page.querySelectorAll<HTMLElement>('[data-row]')].filter(seen) : []
}

const rowOf = (id: string) => [...document.querySelectorAll<HTMLElement>('[data-row]')].find((r) => r.dataset.row === id && seen(r)) ?? null

/** Moves the focus a row down or up, starting with the first row in sight, and gives the row it went to. Null when there is nowhere to go. */
export function stepRow(by: 1 | -1, from = onRow()): HTMLElement | null {
  const rows = rowsNear(from)
  const next = from ? rows[rows.indexOf(from) + by] : (rows.find((r) => r.getBoundingClientRect().top >= 0) ?? rows[0])
  if (!next) return null
  next.focus({ preventScroll: true })
  next.scrollIntoView({ block: 'nearest' })
  return next
}

/** Moves on to a neighbour before a row goes, so J and K carry on from there: the row named, or the one with the focus. */
export function leaveRow(id?: string) {
  const row = id ? rowOf(id) : onRow()
  if (row) void (stepRow(1, row) ?? stepRow(-1, row))
}

/** The id of the row after or before this one, which gets the focus. */
export function neighbour(id: string, by: 1 | -1): string | null {
  const row = rowOf(id)
  return (row && stepRow(by, row)?.dataset.row) || null
}

/** Marks a row's main button for J and K. `keys` are letters that act on the row while it has the focus. */
export const row = (keys: Record<string, (row: HTMLElement) => void> = {}, id = '') => ({
  'data-row': id,
  onKeyDown: (e: KeyboardEvent<HTMLElement>) => {
    if (e.target !== e.currentTarget || !plainKey(e as unknown as globalThis.KeyboardEvent) || dialogOpen()) return
    // Enter works by itself on a button or a link.
    const run = keys[e.key.toLowerCase()] ?? (e.key === 'Enter' && !e.currentTarget.matches('button, a') ? (el: HTMLElement) => el.click() : null)
    if (!run) return
    e.preventDefault()
    run(e.currentTarget)
  },
})
