import { useContext, useEffect, useSyncExternalStore } from 'react'
import { useLocation } from 'react-router-dom'
import { canScan } from './scanner'
import { SideContext } from './split'
import { useIsMobile } from './useIsMobile'
import { useLatest } from './useLatest'

/** What the floating +, or N on a keyboard, adds on the page being looked at: an event on Calendar, a task on Tasks. */
export interface AddHere {
  /** One word, beside the +: "Event". */
  label: string
  run: () => void
}

// By address, since Home and a page on its way out stay mounted beneath the one being looked at.
const pages = new Map<string, AddHere>()
const listeners = new Set<() => void>()
const changed = () => listeners.forEach((l) => l())

/** Whether the floating + shows at all: on phones, and on any Android device. */
export const useFloatingAdd = () => useIsMobile() || canScan

/**
 * Makes the floating + and the N key add this page's own thing, with everything else behind the arrow beside the +. Pass null while
 * the page can't add. Returns whether the + is doing it, so the page leaves the same button out of its header.
 */
export function useAddHere(label: string, run: (() => void) | null | undefined): boolean {
  const { pathname } = useLocation()
  const beside = useContext(SideContext)
  const floating = useFloatingAdd()
  const latest = useLatest(run)
  const on = !!run && !beside
  useEffect(() => {
    if (!on) return
    const add = { label, run: () => latest.current?.() }
    pages.set(pathname, add)
    changed()
    return () => {
      if (pages.get(pathname) === add) pages.delete(pathname)
      changed()
    }
  }, [on, label, pathname, latest])
  return on && floating
}

/** What the page at this address said the + and N should add, if anything. */
export function useAddFor(pathname: string): AddHere | undefined {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => pages.get(pathname),
  )
}
