import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { arrowMenu, arrowRow, isArrow, LIST_SEARCH, stepRow } from '../lib/rows'
import { dialogOpen, sheetsOpen, plainKey, takesText, useKeydown } from '../lib/useKeydown'
import type { Place } from './places'

interface Actions {
  /** Leaves an item that fills the screen; false when none does. */
  leaveFocus: () => boolean
  openShortcuts: () => void
  toggleShortcuts: () => void
  togglePalette: () => void
  newNote: () => void
  speak?: () => void
  addTask: () => void
  addByAi: () => void
  /** Adds what the page is about; absent where a page adds nothing. */
  addHere?: () => void
}

/** How long after G the letter for where to go can come. */
const THEN_MS = 1500

/** G and then a letter goes to a page. The letter is taken before the page hears it, as it may mean something there.
 * `menuOpen` is whether the shortcuts are showing: a sheet of anything else is left alone. */
export function useGoKeys(places: Place[], menuOpen: boolean) {
  const until = useRef(0)
  useKeydown(
    (e) => {
      if (['Shift', 'Control', 'Alt', 'Meta', 'CapsLock'].includes(e.key)) return
      const waiting = e.timeStamp < until.current
      until.current = 0
      if (!plainKey(e) || sheetsOpen(true) > (menuOpen ? 1 : 0)) return
      const key = e.key.toLowerCase()
      const place = waiting && places.find((p) => p.key === key)
      if (place) place.run()
      else if (key === 'g') until.current = e.timeStamp + THEN_MS
      // A letter that goes nowhere does nothing, rather than what it does by itself on the page.
      else if (!waiting || !/^[a-z]$/.test(key)) return
      e.preventDefault()
      e.stopImmediatePropagation()
    },
    true,
    true,
  )
}

/** The keyboard shortcuts that work on every page. */
export function useShortcutKeys({
  leaveFocus,
  openShortcuts,
  toggleShortcuts,
  togglePalette,
  newNote,
  speak,
  addTask,
  addByAi,
  addHere,
}: Actions) {
  const withAlt: Record<string, (() => void) | undefined> = { KeyN: newNote, KeyR: speak, KeyT: addTask, KeyA: addByAi }
  useKeydown((e) => {
    if (e.key === 'Escape' && !dialogOpen() && leaveFocus()) return
    const mod = e.metaKey || e.ctrlKey
    const typing = takesText(e.target)
    const alt = withAlt[e.code]
    const run = (action: () => void) => {
      e.preventDefault()
      action()
    }
    // ⌘? opens or closes the shortcuts, even while typing. So does ⌘/, for a browser that keeps ⌘? for its Help menu.
    if (mod && !e.altKey && (e.key === '?' || e.key === '/' || (e.shiftKey && e.code === 'Slash'))) run(toggleShortcuts)
    else if (mod && e.key.toLowerCase() === 'k') run(togglePalette)
    // In a text field Option/AltGr types letters (ñ, ń), and AltGr reports as Ctrl+Alt.
    else if (e.altKey && !typing && !mod && alt) run(alt)
    // The arrows move through whatever is on top: a menu, a sheet's rows or the page's. Past either end they scroll it.
    else if (isArrow(e.key) && !mod && !e.altKey && !e.shiftKey && !e.defaultPrevented && !e.isComposing) {
      if (typing && !(e.key === 'ArrowDown' && (e.target as HTMLElement).matches(LIST_SEARCH))) return
      if (sheetsOpen(true) > sheetsOpen() ? arrowMenu(e.key) : arrowRow(e.key)) e.preventDefault()
    } else if (!mod && !e.altKey && !typing && !dialogOpen()) {
      if (e.key === '?') run(openShortcuts)
      else if (e.key === '/') run(() => document.querySelector<HTMLInputElement>(LIST_SEARCH)?.focus())
      else if (e.key === 'n' && !e.repeat && addHere) run(addHere)
      else if (!e.defaultPrevented) {
        const by = e.key === 'j' ? 1 : e.key === 'k' ? -1 : 0
        if (by) run(() => void stepRow(by))
      }
    }
  })
}

/** What the Mac app sends: its search hotkey, and that a note was saved from its capture panel. */
export function useMacAppEvents(openSearch: () => void) {
  const qc = useQueryClient()
  useEffect(() => {
    const onRefresh = () => qc.invalidateQueries({ queryKey: ['items'] })
    window.addEventListener('recall:search', openSearch)
    window.addEventListener('recall:refresh', onRefresh)
    return () => {
      window.removeEventListener('recall:search', openSearch)
      window.removeEventListener('recall:refresh', onRefresh)
    }
  }, [openSearch, qc])
}
