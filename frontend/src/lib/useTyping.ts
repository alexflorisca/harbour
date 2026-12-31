import { useEffect, useState } from 'react'
import { takesText } from './useKeydown'

/** Boxes that take a tap, not words. */
const TAPPED = ['checkbox', 'radio', 'file', 'button', 'range', 'color']

const writtenIn = (el: Element | null) =>
  takesText(el) && el?.tagName !== 'SELECT' && !(el instanceof HTMLInputElement && TAPPED.includes(el.type))

/** The least a phone's keyboard takes, more than its bar of suggestions coming and going. */
const KEYBOARD = 120

/** Whether something is being written, on a phone: the keyboard is up, or about to be. Putting the keyboard away ends
 * it, although the box keeps the caret. */
export function useTyping(): boolean {
  const [typing, setTyping] = useState(false)
  useEffect(() => {
    const look = () => setTyping(writtenIn(document.activeElement))
    // The focus is nowhere between leaving one box and reaching the next.
    const out = () => requestAnimationFrame(look)
    const height = () => window.visualViewport?.height ?? window.innerHeight
    let last = height()
    // The keyboard can go, and come back at a tap, while the box keeps its focus.
    const resized = () => {
      const now = height()
      if (now - last > KEYBOARD) setTyping(false)
      else if (last - now > KEYBOARD) look()
      else return
      last = now
    }
    document.addEventListener('focusin', look)
    document.addEventListener('focusout', out)
    window.visualViewport?.addEventListener('resize', resized)
    return () => {
      document.removeEventListener('focusin', look)
      document.removeEventListener('focusout', out)
      window.visualViewport?.removeEventListener('resize', resized)
    }
  }, [])
  return typing
}
