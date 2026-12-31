import { useEffect } from 'react'
import { isOnTop, sheetHost } from './leaving'

const STOPS =
  'a[href], button, input, select, textarea, summary, iframe, audio[controls], video[controls], [tabindex], [contenteditable="true"]'

/** Everything Tab stops at inside something, in order. */
export const tabStops = (inside: Element) =>
  [...inside.querySelectorAll<HTMLElement>(STOPS)].filter(
    (el) =>
      el.tabIndex >= 0 &&
      !el.matches(':disabled') &&
      !el.closest('[inert]') &&
      el.getClientRects().length > 0 &&
      (el.checkVisibility?.({ visibilityProperty: true }) ?? true),
  )

/** What opens by itself over a pop-up and has its own way with Tab. */
const APART = '[role="dialog"], [role="alertdialog"], [role="menu"], [data-sonner-toaster]'

/**
 * Keeps the focus in something that covers the page, for as long as it's open: it goes there on opening, so a screen
 * reader says what has opened, and Tab goes round inside it rather than on to the page behind. A box that takes the
 * focus itself keeps it. With `giveBack`, for what is hidden rather than taken away, the focus then goes back to where
 * it was; a sheet does that itself (lib/giveBack.ts).
 */
export function useKeepFocus(panel: HTMLElement | null, open = true, giveBack = false) {
  useEffect(() => {
    if (!panel || !open) return
    const before = document.activeElement as HTMLElement | null
    if (!panel.contains(before)) {
      panel.tabIndex = -1
      panel.focus({ preventScroll: true })
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Tab' || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return
      if (sheetHost().contains(panel) && !isOnTop(panel)) return
      const at = document.activeElement
      const apart = at?.closest(APART)
      if (apart && apart !== panel && !apart.contains(panel)) return
      const stops = tabStops(panel)
      const [first, last] = [stops[0], stops.at(-1)]
      const inside = at !== panel && panel.contains(at)
      if (inside && at !== (e.shiftKey ? first : last)) return
      e.preventDefault()
      ;(e.shiftKey ? last : first)?.focus()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      const now = document.activeElement
      if (giveBack && before?.isConnected && (!now || now === document.body || panel.contains(now))) before.focus({ preventScroll: true })
    }
  }, [panel, open, giveBack])
}
