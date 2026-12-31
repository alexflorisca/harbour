import { createContext, useCallback, useContext, useSyncExternalStore } from 'react'
import { useNavigate, type NavigateOptions, type To } from 'react-router-dom'
import { useIsMobile } from './useIsMobile'

/**
 * Side by side, on desktop: a second page open to the right of the main one, such as Tasks beside a note being
 * written. Its address and width are kept, so it is still there after a reload.
 */
export interface Split {
  /** The page open beside the main one, or null when there is none. */
  url: string | null
  /** The side page's width in pixels. */
  width: number
  /** Goes up each time something is opened beside, so the side page starts over at the new address. */
  opened: number
}

const KEY = 'recall.split'
const LAST = 'recall.split.last'
export const SPLIT_MIN = 320
const SPLIT_DEFAULT = 440

let split: Split = load()
const listeners = new Set<() => void>()

function load(): Split {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) ?? '')
    // A list kept from before lists stopped opening beside is dropped.
    return { url: typeof s.url === 'string' && !isList(s.url) ? s.url : null, width: Number(s.width) || SPLIT_DEFAULT, opened: 0 }
  } catch {
    return { url: null, width: SPLIT_DEFAULT, opened: 0 }
  }
}

function set(next: Partial<Split>) {
  split = { ...split, ...next }
  localStorage.setItem(KEY, JSON.stringify({ url: split.url, width: split.width }))
  listeners.forEach((l) => l())
}

export function useSplit(): Split {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => split,
  )
}

/** Opens a page beside the main one, or swaps the side page for it. */
export const openBeside = (url: string) => set({ url, opened: split.opened + 1 })
export const closeBeside = () => {
  if (split.url) localStorage.setItem(LAST, split.url)
  set({ url: null })
}
/** Opens the side page at the last page it showed (Tasks the first time), or closes it. */
export const toggleBeside = () => (split.url ? closeBeside() : openBeside(localStorage.getItem(LAST) ?? '/tasks'))
/** Called by the side page as it moves about, so a reload brings back where it was. */
export const keepSideUrl = (url: string) => {
  if (split.url !== null && url !== split.url) set({ url })
}
export const setSplitWidth = (width: number) => set({ width: Math.round(width) })

/** Turns an address React Router was given into a plain path and query. */
function toUrl(to: To): string {
  if (typeof to === 'string') return to
  return `${to.pathname ?? '/'}${to.search ?? ''}${to.hash ?? ''}`
}

/** True inside the side page, where things open in place rather than beside again. */
export const SideContext = createContext(false)

// Set for the length of one click or key press that asked for side by side (Shift, or "Open side by side").
let beside = false
/** Makes the navigation this click or key press starts open beside instead. */
export function markBeside() {
  beside = true
  setTimeout(() => (beside = false))
}

/** Whether the click or key press under way asked for that. */
export const askedBeside = () => beside

/** True when a click or key press with Shift held should open beside: desktop only, and never in a text field. */
export function wantsBeside(e: { shiftKey: boolean; target: EventTarget | null }, mobile: boolean): boolean {
  const t = e.target as HTMLElement | null
  const typing = !!t && (t.isContentEditable || ['TEXTAREA', 'SELECT'].includes(t.tagName))
  return e.shiftKey && !mobile && !typing
}

/** A list of notes (a notebook, a tag, a search, All items) rather than one note or a page. Lists never open beside. */
export function isList(url: string): boolean {
  const u = new URL(url, 'http://x')
  return u.pathname === '/' && !u.searchParams.get('item')
}

/**
 * useNavigate for places that can open things beside: the sidebar, the rail and search. A navigation started by a
 * click marked with markBeside goes to the side page instead of the main one.
 */
export function useSplitNavigate() {
  const navigate = useNavigate()
  const mobile = useIsMobile()
  const inSide = useContext(SideContext)
  return useCallback(
    (to: To, opts?: NavigateOptions) => {
      if (beside && !mobile && !inSide && !isList(toUrl(to))) {
        beside = false
        openBeside(toUrl(to))
      } else navigate(to, opts)
    },
    [navigate, mobile, inSide],
  ) as ReturnType<typeof useNavigate>
}
