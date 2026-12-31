import { useEffect } from 'react'
import { useLatest } from './useLatest'

/** Listens for keys on the whole page, always with the newest handler. With `first`, before anything on the page hears them. */
export function useKeydown(handler: (e: KeyboardEvent) => unknown, active = true, first = false) {
  const latest = useLatest(handler)
  useEffect(() => {
    if (!active) return
    const onKey = (e: KeyboardEvent) => latest.current(e)
    window.addEventListener('keydown', onKey, first)
    return () => window.removeEventListener('keydown', onKey, first)
  }, [active, first, latest])
}

/** Whether what has focus takes text, so letters pressed there aren't shortcuts. */
export function takesText(target: EventTarget | null) {
  const el = target as HTMLElement | null
  return !!el && (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName))
}

/** A key pressed by itself, once, and not into text: a letter that can be a shortcut. */
export const plainKey = (e: Pick<KeyboardEvent, 'metaKey' | 'ctrlKey' | 'altKey' | 'shiftKey' | 'repeat' | 'target'>) =>
  !e.metaKey && !e.ctrlKey && !e.altKey && !e.shiftKey && !e.repeat && !takesText(e.target)

/** How many sheets (and, with `menus`, menus) are open over the page, leaving out any on their way out. */
export const sheetsOpen = (menus = false) =>
  [...document.querySelectorAll(menus ? '[role="dialog"], [role="menu"]' : '[role="dialog"]')].filter((el) => !el.closest('[inert]')).length

export const dialogOpen = () => sheetsOpen() > 0

/** Whether a box or a menu had its own use for a key, which it says with preventDefault. A note's text always says that
 * of Escape, and does nothing with it. */
export const keyUsed = (e: KeyboardEvent) =>
  e.defaultPrevented && !(e.key === 'Escape' && (e.target as HTMLElement).closest?.('.ProseMirror'))

/** What Escape closes, the newest last. Only one thing closes for each press. */
const closers: (() => unknown)[] = []
if (typeof window !== 'undefined')
  window.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || keyUsed(e) || e.isComposing || e.repeat || !closers.length) return
    if ([...closers].reverse().some((close) => close() !== false)) {
      e.preventDefault()
      e.stopImmediatePropagation()
    }
  })

/** Closes something with Escape, unless something opened since is still open. Give false to leave it to what's under. */
export function useEscape(onEscape: () => unknown, active = true) {
  const latest = useLatest(onEscape)
  useEffect(() => {
    if (!active) return
    const close = () => latest.current()
    closers.push(close)
    return () => void closers.splice(closers.indexOf(close), 1)
  }, [active, latest])
}
