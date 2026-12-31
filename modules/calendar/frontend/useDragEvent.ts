import { useEffect, useRef, useState } from 'react'

/** Drags settle on the quarter hour. */
const SNAP = 15
/** How far a mouse moves before a click becomes a drag. */
const SLOP = 4
/** How long a finger rests on an event to pick it up; moving sooner scrolls or swipes instead. */
const HOLD_MS = 350
/** The bottom of an event, which lengthens it rather than moves it. */
const EDGE = { mouse: 8, touch: 16 }

export interface Span {
  from: number
  to: number
}

/** Where a drag of `by` minutes leaves an event, kept within its day and at least a quarter of an hour long. */
export function dragged(at: Span, by: number, edge: boolean): Span {
  const snap = (m: number) => Math.round(m / SNAP) * SNAP
  if (edge) return { from: at.from, to: Math.min(24 * 60, Math.max(at.from + SNAP, snap(at.to + by))) }
  const long = at.to - at.from
  const from = Math.min(24 * 60 - long, Math.max(0, snap(at.from + by)))
  return { from, to: from + long }
}

/**
 * Picking up an event on the day's timeline: with a mouse straight away, with a finger after holding it a moment.
 * Its body moves it, and its bottom edge changes when it ends. Returns where it is while it is held.
 */
export function useDragEvent(el: HTMLElement | null, at: Span, perHour: number, enabled: boolean, onDrop: (to: Span) => void) {
  const [held, setHeld] = useState<Span | null>(null)
  const latest = useRef({ at, onDrop })
  useEffect(() => {
    latest.current = { at, onDrop }
  })

  useEffect(() => {
    if (!el || !enabled) return
    let start: { y: number; at: Span; edge: boolean; touch: boolean } | null = null
    let to: Span | null = null
    let timer: ReturnType<typeof setTimeout> | undefined
    let justDropped = false

    const pickUp = () => {
      if (!start) return
      to = start.at
      setHeld(to)
    }
    const follow = (y: number) => {
      if (!start || !to) return
      const next = dragged(start.at, ((y - start.y) / perHour) * 60, start.edge)
      if (next.from !== to.from || next.to !== to.to) setHeld((to = next))
    }
    const finish = (drop: boolean) => {
      clearTimeout(timer)
      const was = start?.at
      const end = to
      start = to = null
      if (!end || !was) return
      setHeld(null)
      // The click that follows letting go isn't a tap on the event.
      justDropped = true
      setTimeout(() => (justDropped = false))
      if (drop && (end.from !== was.from || end.to !== was.to)) latest.current.onDrop(end)
    }
    const begin = (y: number, touch: boolean) => {
      const box = el.getBoundingClientRect()
      const edge = box.height >= 36 && box.bottom - y <= EDGE[touch ? 'touch' : 'mouse']
      start = { y, at: latest.current.at, edge, touch }
    }

    const mouseMove = (e: MouseEvent) => {
      if (!start) return
      if (!to && Math.abs(e.clientY - start.y) >= SLOP) pickUp()
      follow(e.clientY)
    }
    const mouseUp = () => {
      stopMouse()
      finish(true)
    }
    const stopMouse = () => {
      window.removeEventListener('mousemove', mouseMove)
      window.removeEventListener('mouseup', mouseUp)
    }
    const mouseDown = (e: MouseEvent) => {
      if (e.button || e.metaKey || e.ctrlKey || e.shiftKey) return
      begin(e.clientY, false)
      window.addEventListener('mousemove', mouseMove)
      window.addEventListener('mouseup', mouseUp)
    }

    const touchStart = (e: TouchEvent) => {
      if (e.touches.length > 1) return finish(false)
      begin(e.touches[0].clientY, true)
      timer = setTimeout(pickUp, HOLD_MS)
    }
    const touchMove = (e: TouchEvent) => {
      if (!start) return
      if (!to) {
        // Moved before it was picked up: a scroll, or a swipe to another day.
        if (Math.abs(e.touches[0].clientY - start.y) > SLOP) finish(false)
        return
      }
      // Held: the page mustn't scroll under it, nor the day swipe away.
      e.preventDefault()
      e.stopPropagation()
      follow(e.touches[0].clientY)
    }
    const touchEnd = (e: TouchEvent) => {
      if (to) e.preventDefault()
      finish(true)
    }
    const cancel = () => finish(false)
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || !to) return
      e.stopPropagation()
      stopMouse()
      finish(false)
    }
    const click = (e: MouseEvent) => {
      if (!justDropped) return
      e.preventDefault()
      e.stopPropagation()
    }
    // A long press would open the link's own menu.
    const menu = (e: Event) => start?.touch && e.preventDefault()
    const native = (e: Event) => e.preventDefault()

    el.addEventListener('mousedown', mouseDown)
    el.addEventListener('touchstart', touchStart, { passive: true })
    el.addEventListener('touchmove', touchMove, { passive: false })
    el.addEventListener('touchend', touchEnd)
    el.addEventListener('touchcancel', cancel)
    el.addEventListener('click', click, true)
    el.addEventListener('contextmenu', menu)
    el.addEventListener('dragstart', native)
    window.addEventListener('keydown', key, true)
    return () => {
      clearTimeout(timer)
      stopMouse()
      el.removeEventListener('mousedown', mouseDown)
      el.removeEventListener('touchstart', touchStart)
      el.removeEventListener('touchmove', touchMove)
      el.removeEventListener('touchend', touchEnd)
      el.removeEventListener('touchcancel', cancel)
      el.removeEventListener('click', click, true)
      el.removeEventListener('contextmenu', menu)
      el.removeEventListener('dragstart', native)
      window.removeEventListener('keydown', key, true)
    }
  }, [el, enabled, perHour])

  return held
}
