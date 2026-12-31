import { useEffect, useRef, type ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { listenThroughFrames } from './frames'

// How far a sheet must be pulled, as a share of its height, for letting go to close it; a flick closes from less.
const CLOSE_SHARE = 0.25
const CLOSE_MAX = 160
// A flick this fast (px per ms) counts as meaning it, however far the sheet has moved.
const FLING = 0.5
const FLING_MIN = 24
// Sideways it takes as much as ticking a row in a list does (components/Swipe.tsx), and a longer flick, as reading an
// email moves the finger about more than reading a list.
const SIDE_SHARE = 0.4
const SIDE_MIN = 96
const SIDE_MAX = 180
const SIDE_FLING_MIN = 48
// How much more sideways than up or down a finger must go for it not to be a crooked scroll.
const SIDE_LEAN = 1.5
// Movement below this doesn't yet say which way the finger is going.
const SLOP = 4
// Closing can wait for the page behind to be drawn. A sheet still open this long (ms) after it slid away isn't closing.
const CLOSE_WAIT = 1500
const EASE = 'cubic-bezier(0.32, 0.72, 0, 1)'

/** What sliding a sheet to one side does. */
export interface SwipeSide {
  icon: ReactNode
  label: string
  run: () => void
  /** The sheet comes back before `run`, which asks something more. Otherwise it slides off the screen, and `run` closes it. */
  stays?: boolean
}
/** By the way the finger goes. */
export type SwipeSides = Partial<Record<'left' | 'right', SwipeSide>>

/** The element's parent, stepping out of a frame to the page that holds it. */
const outward = (el: Element): Element | null => el.parentElement ?? el.ownerDocument.defaultView?.frameElement ?? null

/** Whether a touch on `el` belongs to something in `panel`: a scroller not at its top or zoomed in, or a text field. */
function taken(el: Element | null, panel: HTMLElement) {
  for (; el; el = outward(el)) {
    if (el.scrollTop > 0 || el.hasAttribute?.('data-zoomed') || /^(textarea|input|select)$/i.test(el.tagName)) return true
    if (el === panel) return false
  }
  return false
}

/** The same for a finger going sideways: something that scrolls sideways or is zoomed in, or a text field. */
function takenSideways(el: Element | null, panel: HTMLElement) {
  for (; el; el = outward(el)) {
    if (el.hasAttribute?.('data-zoomed') || /^(textarea|input|select)$/i.test(el.tagName)) return true
    if (el === panel) return false
    if (el.scrollWidth > el.clientWidth + SLOP) {
      const { overflowX } = getComputedStyle(el)
      // A whole page scrolls unless told not to; anything else only when told to.
      if (/auto|scroll/.test(overflowX) || (el === el.ownerDocument.documentElement && overflowX === 'visible')) return true
    }
  }
  return false
}

/** Makes a change to `els` at once, whatever CSS transition they have. */
function atOnce(els: (HTMLElement | null)[], change: () => void) {
  els.forEach((el) => el && (el.style.transition = 'none'))
  change()
  els.forEach((el) => {
    if (!el) return
    // Read so the browser takes in the change before transitions come back.
    void el.offsetHeight
    el.style.transition = ''
  })
}

/**
 * Slide a phone's bottom sheet down with a finger to close it: from its header at any time, and from its content
 * when that is scrolled to the top. Touch only, and only while the sheet is a bottom sheet (below the md breakpoint).
 *
 * The panel is moved directly, without re-rendering, so it stays under the finger. Same-origin frames in the panel
 * (an email's body) keep their touches to themselves, so they are listened to as well.
 *
 * With `sides`, sliding it sideways does something too, on a screen of any size. While it's aside the scrim has
 * `data-swiping` (the side) and `data-armed` (letting go now would do it), and `--swipe-x` and `--swipe-y`, the middle
 * of the space opening up beside the sheet, for showing what it will do.
 *
 * `scrim` fades as the sheet leaves. A sheet that stays mounted when closed, like the add menu, works too.
 */
export function useSheetSwipe(
  panel: HTMLElement | null,
  scrim: HTMLElement | null,
  enabled: boolean,
  onClose: () => void,
  sides?: SwipeSides,
) {
  const close = useRef(onClose)
  const beside = useRef(sides)
  useEffect(() => {
    close.current = onClose
    beside.current = sides
  })

  useEffect(() => {
    if (!panel || !enabled) return
    // Which ways this touch may take the sheet.
    let start: { x: number; y: number; down: boolean; side: boolean } | null = null
    let moving: 'down' | 'side' | null = null
    // The sheet's place on the screen when it began to go sideways.
    let box = new DOMRect()
    let leaving = false
    let offset = 0
    let last = { at: 0, t: 0, v: 0 }
    let gone: Animation[] = []
    let waiting: number | undefined

    // `translate` rather than `transform`, which the sheet's opening animation uses.
    const shift = (by: number) => (moving === 'side' ? `${by}px 0` : `0 ${by}px`)
    const place = (by: number) => {
      offset = by
      panel.style.translate = by ? shift(by) : ''
    }
    const sideOf = (x: number) => (x > 0 ? 'right' : 'left')
    const sideAt = () => Math.min(SIDE_MAX, Math.max(SIDE_MIN, box.width * SIDE_SHARE))
    /** Says on the scrim which side is opening up, and whether letting go would do what's there. */
    const show = (x: number) => {
      if (!scrim) return
      if (!x) {
        delete scrim.dataset.swiping
        delete scrim.dataset.armed
        return
      }
      scrim.dataset.swiping = sideOf(x)
      scrim.dataset.armed = String(Math.abs(x) >= sideAt())
      // Counted from inside its borders, which keep clear of a phone's own buttons.
      const from = scrim.getBoundingClientRect()
      const middle = x > 0 ? box.left + SIDE_MIN / 2 : box.right - SIDE_MIN / 2
      scrim.style.setProperty('--swipe-x', `${middle - from.left - scrim.clientLeft}px`)
      scrim.style.setProperty('--swipe-y', `${box.top + box.height / 2 - from.top - scrim.clientTop}px`)
    }
    const settle = (then?: () => void) => {
      const from = offset && shift(offset)
      start = null
      moving = null
      atOnce([panel], () => place(0))
      if (!from) return void (panel.style.willChange = '')
      const back = panel.animate([{ translate: from }, { translate: '0 0' }], { duration: 280, easing: EASE })
      back.onfinish = () => {
        if (!moving && !leaving) {
          panel.style.willChange = ''
          show(0)
        }
        then?.()
      }
    }
    /** Puts the panel back in its place, ready to be opened again. */
    const release = () => {
      clearTimeout(waiting)
      atOnce([panel, scrim], () => {
        place(0)
        show(0)
        panel.style.willChange = ''
        gone.forEach((a) => a.cancel())
      })
      gone = []
      moving = null
      leaving = false
    }
    const leave = (speed: number, then: () => void) => {
      leaving = true
      // Off the bottom of the screen, or off the side it's going to.
      const to = moving === 'down' ? panel.offsetHeight : offset > 0 ? window.innerWidth - box.left : -box.right
      const left = Math.abs(to - offset)
      // It leaves at the finger's speed, within limits that keep it from looking abrupt or sluggish.
      const timing = { duration: Math.min(300, Math.max(140, left / Math.max(speed, 1))), easing: 'ease-out', fill: 'forwards' } as const
      const fade = scrim?.animate({ backgroundColor: 'transparent', backdropFilter: 'blur(0)' }, timing)
      const slide = panel.animate({ translate: shift(to) }, timing)
      gone = fade ? [slide, fade] : [slide]
      // A sheet kept in the address closes a few frames after it's asked to. It stays off the screen until then (the
      // clean-up below puts it back), or it would show again for a moment.
      slide.onfinish = () => {
        waiting = window.setTimeout(release, CLOSE_WAIT)
        show(0)
        flushSync(then)
      }
    }

    // Measured on the screen: inside a frame, clientY is counted from the frame, which moves with the sheet.
    const onStart = (e: TouchEvent) => {
      if (leaving) return
      if (e.touches.length > 1) return settle()
      // On a page zoomed in with two fingers, dragging moves around the page.
      if ((window.visualViewport?.scale ?? 1) > 1.01) return
      const target = e.target as Element | null
      const down = window.matchMedia('(max-width: 767px)').matches && !taken(target, panel)
      const side = !!(beside.current?.left || beside.current?.right) && !takenSideways(target, panel)
      if (!down && !side) return
      const t = e.touches[0]
      start = { x: t.screenX, y: t.screenY, down, side }
      last = { at: 0, t: e.timeStamp, v: 0 }
    }
    const onMove = (e: TouchEvent) => {
      if (!start || leaving) return
      const t = e.touches[0]
      const dx = t.screenX - start.x
      const dy = t.screenY - start.y
      if (!moving) {
        if (Math.abs(dx) < SLOP && Math.abs(dy) < SLOP) return
        const side = start.side && !!beside.current?.[sideOf(dx)] && Math.abs(dx) > Math.abs(dy) * SIDE_LEAN
        const down = start.down && dy > Math.abs(dx)
        // Any other way, or already scrolling: the browser has this one until the finger lifts.
        if ((!side && !down) || !e.cancelable) {
          start = null
          return
        }
        moving = side ? 'side' : 'down'
        if (side) box = panel.getBoundingClientRect()
        last.at = side ? start.x : start.y
        panel.style.transition = 'none'
        // Given a layer of its own, it moves without being painted again for each frame.
        panel.style.willChange = 'translate'
      }
      // Without this the page behind would scroll or refresh too.
      if (e.cancelable) e.preventDefault()
      const at = moving === 'side' ? t.screenX : t.screenY
      const elapsed = e.timeStamp - last.t
      if (elapsed > 0) last = { at, t: e.timeStamp, v: 0.6 * ((at - last.at) / elapsed) + 0.4 * last.v }
      if (moving === 'down') return place(Math.max(0, dy))
      // Towards a side with nothing to do, it stays where it is.
      const x = beside.current?.[sideOf(dx)] ? dx : 0
      place(x)
      show(x)
    }
    const onEnd = (e: TouchEvent) => {
      if (!moving || leaving) {
        start = null
        return
      }
      // A finger that stopped before lifting isn't flicking.
      const v = e.timeStamp - last.t > 80 ? 0 : last.v
      if (moving === 'side') {
        const side = beside.current?.[sideOf(offset)]
        const x = Math.abs(offset)
        const speed = offset > 0 ? v : -v
        const meant = (x >= sideAt() && speed > -FLING) || (speed > FLING && x > SIDE_FLING_MIN)
        if (!side || !meant) settle()
        else if (side.stays) settle(side.run)
        else leave(speed, side.run)
        return
      }
      const far = offset >= Math.min(CLOSE_MAX, panel.offsetHeight * CLOSE_SHARE)
      if ((far && v > -FLING) || (v > FLING && offset > FLING_MIN)) leave(v, () => close.current())
      else settle()
    }
    const onCancel = () => {
      if (!leaving) settle()
    }

    const stop = listenThroughFrames(panel, { touchstart: onStart, touchmove: onMove, touchend: onEnd, touchcancel: onCancel })
    return () => {
      stop()
      gone.forEach((a) => (a.onfinish = null))
      release()
    }
  }, [panel, scrim, enabled])
}
