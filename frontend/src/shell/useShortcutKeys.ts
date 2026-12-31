import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { arrowMenu, arrowRow, arrowScroll, isArrow, leavesText, LIST_SEARCH, stepRow } from '../lib/rows'
import { dialogOpen, keyUsed, sheetsOpen, plainKey, takesText, useKeydown } from '../lib/useKeydown'
import { appPressed, goAction, keysOf, letterFor, type AppAction } from '../lib/shortcuts'
import type { Place } from './places'

interface Actions {
  /** Leaves an item that fills the screen; false when none does. */
  leaveFocus: () => boolean
  toggleShortcuts: () => void
  togglePalette: () => void
  newNote: () => void
  /** Quick add, already listening; absent where speech can't be read. */
  quickSpeak?: () => void
  addTask: () => void
  quickAdd: () => void
  /** From something opened from the search, back to it; false when there's none to go back to. */
  backToSearch: () => boolean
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
      const place = waiting && places.find((p) => keysOf(goAction(p)).includes(key.toUpperCase()))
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
  toggleShortcuts,
  togglePalette,
  newNote,
  quickSpeak,
  addTask,
  quickAdd,
  addHere,
  backToSearch,
}: Actions) {
  const run: Partial<Record<AppAction, () => void>> = {
    'app.search': togglePalette,
    'app.here': addHere,
    'app.note': newNote,
    'app.task': addTask,
    'app.ai': quickAdd,
    'app.speak': quickSpeak ?? quickAdd,
    'app.find': () => document.querySelector<HTMLInputElement>(LIST_SEARCH)?.focus(),
    'app.shortcuts': toggleShortcuts,
  }
  useKeydown((e) => {
    if (e.key === 'Escape' && !keyUsed(e) && !dialogOpen() && leaveFocus()) return
    // The Mac, Windows and Linux apps ask for a new note by sending ⌥N, whatever its keys are here.
    if (!e.isTrusted && e.altKey && e.code === 'KeyN') return newNote()
    const typing = takesText(e.target)
    const held = e.metaKey || e.ctrlKey || e.altKey
    // The arrows move through whatever is on top: a menu, a sheet or the page. Past either end they scroll it.
    if (isArrow(e.key)) {
      if (held || e.shiftKey || e.defaultPrevented || e.isComposing) return
      const el = e.target as HTMLElement
      // The search has its own, and in a box they first move the cursor. Held down, they stop at its end.
      if (el.closest?.('[cmdk-root]') || (typing && (!leavesText(el, e.key) || (e.repeat && !el.matches('input'))))) return
      const way = e.key
      const moved =
        sheetsOpen(true) > sheetsOpen()
          ? arrowMenu(way)
          : arrowRow(way, true) || (way === 'ArrowLeft' && !typing && !e.repeat && backToSearch()) || arrowRow(way) || (!typing && arrowScroll(way))
      if (moved) e.preventDefault()
      return
    }
    const action = appPressed(e)
    const act = action && run[action]
    if (act) {
      // With ⌘ held it works anywhere, even while typing. ⌥ types letters (ñ, ń), so not then, and a key by itself is
      // for the page, so not with a sheet open either.
      if (!e.metaKey && !e.ctrlKey && (typing || (!e.altKey && dialogOpen()))) return
      e.preventDefault()
      if (!e.repeat) act()
      return
    }
    if (e.defaultPrevented || dialogOpen()) return
    const letter = letterFor(e, 'lists', 'jk')
    if (!letter) return
    e.preventDefault()
    stepRow(letter === 'j' ? 1 : -1)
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
