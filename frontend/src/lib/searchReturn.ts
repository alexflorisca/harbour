/** The search that something was opened from, so ← in it can go back to the same results. */

import { keyOf, topOver } from './over'

export interface LeftSearch {
  /** The page it was opened on. */
  from: string
  input: string
  /** The kind it was narrowed to. */
  only: string | null
  /** The result that was opened, and how far down the list was. */
  selected: string
  scroll: number
}

let left: { search: LeftSearch; opened: string } | null = null

/** Opens a result with `open`, remembering the search if it opened over the page. */
export function openFromSearch(search: LeftSearch, open: () => void) {
  left = null
  const stop = keepOpened((opened) => (left = { search, opened }))
  try {
    open()
  } finally {
    stop()
  }
}

let heard: ((opened: string) => void) | null = null
function keepOpened(fn: (opened: string) => void) {
  heard = fn
  return () => void (heard = null)
}

/** Called with everything that opens over the page. Opened again from somewhere else, it no longer leads back. */
export function openedOver(key: string) {
  if (heard) heard(key)
  else if (left?.opened === key) left = null
}

/** The search to go back to from what is on top, if it was opened from one. */
export function searchBehind(): LeftSearch | null {
  const top = topOver()
  return left && top && keyOf(top) === left.opened ? left.search : null
}
