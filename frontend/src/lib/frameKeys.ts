import { useEffect, type RefObject } from 'react'

/** How long the focus may be in a frame before it's looked at: a second click of two comes within it. */
const LOOK_MS = 300

/**
 * Gives the keys back to Harbour after a click in a frame, so Escape and the shortcuts go on working. Safari and the
 * Mac app never pass on keys pressed in a frame that can't run scripts, or in one from another address.
 *
 * Words being selected there keep the focus, or they couldn't be copied. What can't be looked into, such as a PDF,
 * keeps it until the pointer comes out.
 */
export function useKeysBack(frame: RefObject<HTMLIFrameElement | null>) {
  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | undefined
    const inside = () => !!frame.current && document.activeElement === frame.current
    const back = () => {
      frame.current?.blur()
      window.focus()
    }
    const selecting = () => {
      try {
        const doc = frame.current?.contentDocument
        return doc ? !doc.getSelection()?.isCollapsed && !!doc.getSelection()?.toString() : null
      } catch {
        return null
      }
    }
    const look = () => {
      if (!inside()) return clearInterval(timer)
      if (selecting() === false) back()
    }
    const onBlur = () => {
      clearInterval(timer)
      timer = setInterval(look, LOOK_MS)
    }
    const onMove = () => {
      if (inside() && selecting() === null) back()
    }
    window.addEventListener('blur', onBlur)
    window.addEventListener('pointermove', onMove)
    return () => {
      clearInterval(timer)
      window.removeEventListener('blur', onBlur)
      window.removeEventListener('pointermove', onMove)
    }
  }, [frame])
}
