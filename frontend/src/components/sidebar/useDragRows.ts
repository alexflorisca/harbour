import { useEffect, useRef, useState, type RefObject } from 'react'
import type { Spot } from '../../lib/sidebar'

/** How far a mouse moves before a click becomes a drag. */
const SLOP = 5
/** How long a finger rests on a row to pick it up; moving sooner scrolls instead. */
const HOLD_MS = 350
/** How long a row is held over a closed folder before it opens. */
const OPEN_MS = 500
/** This near the top or bottom, the list scrolls. */
const EDGE = 36

/** A row's place on screen. `box` is the row itself, without what a folder has open beneath it. */
export interface RowBox {
  id: string
  spot: Spot
  box: { top: number; bottom: number }
  /** The folder this row is directly inside, if any. */
  parent?: string
}

export interface Drop {
  spot: Spot
  by: { before: string } | { after: string } | null
}

/**
 * Where a row let go at `y` would go among `rows`, listed from the top without the one being dragged. Under the last
 * row of a folder there are two answers: over that row's lower half it's the end of the folder, and past it, after the
 * folder.
 */
export function dropAt(rows: RowBox[], y: number): Drop & { at: RowBox; edge: 'top' | 'bottom' } {
  const found = rows.findIndex((r) => (r.box.top + r.box.bottom) / 2 > y)
  const i = found < 0 ? rows.length : found
  const next = rows[i] as RowBox | undefined
  const prev = rows[i - 1] as RowBox | undefined
  const endOfFolder = prev && prev.spot !== (next?.spot ?? 'shown') && next?.parent !== prev.id && y < prev.box.bottom
  if (endOfFolder) return { spot: prev.spot, by: { after: prev.id }, at: prev, edge: 'bottom' }
  // More isn't one of the entries: it's always after the rest.
  if (next && next.id !== 'more') return { spot: next.spot, by: { before: next.id }, at: next, edge: 'top' }
  const last = rows.findLast((r) => r.spot === 'shown' && r.id !== 'more')
  return { spot: 'shown', by: last ? { after: last.id } : null, at: next ?? prev!, edge: next ? 'top' : 'bottom' }
}

interface Held {
  id: string
  x: number
  y: number
  /** Where it would land, and the line that shows it; null over where it already is. */
  drop: (Drop & { top: number; left: number; width: number }) | null
}

interface Options {
  /** Whether a row can go inside a group. */
  canGroup: (id: string) => boolean
  /** Opens a closed folder a row is held over. */
  open: (id: string) => void
  onDrop: (id: string, drop: Drop) => void
}

/** The part of a row that stays when it's closed. */
const headOf = (row: Element) => row.querySelector('button, h3') ?? row

/**
 * Picking up a row of the sidebar (`data-row`, in a `data-spot`): with a mouse by dragging it, with a finger after
 * holding it a moment. Escape puts it back. Returns the row being held.
 */
export function useDragRows(list: RefObject<HTMLElement | null>, options: Options) {
  const [held, setHeld] = useState<Held | null>(null)
  const latest = useRef(options)
  useEffect(() => {
    latest.current = options
  })

  useEffect(() => {
    const el = list.current
    if (!el) return
    let start: { row: HTMLElement; x: number; y: number; touch: boolean } | null = null
    let at: { x: number; y: number } | null = null
    let drop: Held['drop'] = null
    let hold: ReturnType<typeof setTimeout> | undefined
    let frame = 0
    let over: { id: string; since: number } | null = null
    let justDropped = false

    const look = () => {
      if (!start || !at) return
      const { row } = start
      const id = row.dataset.row!
      const all = [...el.querySelectorAll<HTMLElement>('[data-row]')].filter((r) => !r.closest('[inert]') && !row.contains(r))
      const { canGroup, open } = latest.current
      const boxes = all
        .filter((r) => canGroup(id) || !r.dataset.spot!.startsWith('group:'))
        .map((r): RowBox & { el: HTMLElement } => ({
          id: r.dataset.row!,
          spot: r.dataset.spot as Spot,
          box: headOf(r).getBoundingClientRect(),
          parent: r.parentElement?.closest<HTMLElement>('[data-row]')?.dataset.row,
          el: r,
        }))
      const own = row.getBoundingClientRect()
      const { y } = at
      if (!boxes.length || (y >= own.top && y <= own.bottom)) drop = null
      else {
        const { at: near, edge, ...to } = dropAt(boxes, y)
        const box = headOf(boxes.find((b) => b.id === near.id)!.el).getBoundingClientRect()
        // Past the end of an open folder, the line goes under all of it.
        const whole = boxes.find((b) => b.id === near.id)!.el.getBoundingClientRect()
        const level = boxes.find((b) => b.spot === to.spot) ?? near
        const line = headOf(boxes.find((b) => b.id === level.id)!.el).getBoundingClientRect()
        drop = { ...to, top: edge === 'top' ? box.top : whole.bottom, left: line.left + 8, width: line.width - 16 }
      }

      const under = boxes.find((b) => y >= b.box.top && y <= b.box.bottom)
      const closed = under && (under.id === 'more' || (under.id.startsWith('group:') && canGroup(id))) && under.el.querySelector('[inert]')
      if (!closed) over = null
      else if (over?.id !== under.id) over = { id: under.id, since: Date.now() }
      else if (Date.now() - over.since > OPEN_MS) {
        over = null
        open(under.id)
      }
      setHeld({ id, ...at, drop })
    }
    // Looked at every frame, as folders open and the list scrolls under a pointer that's still.
    const tick = () => {
      if (!at) return
      const { top, bottom } = el.getBoundingClientRect()
      if (at.y < top + EDGE) el.scrollTop -= 6
      else if (at.y > bottom - EDGE) el.scrollTop += 6
      look()
      frame = requestAnimationFrame(tick)
    }
    const pickUp = () => {
      if (!start) return
      at = { x: start.x, y: start.y }
      start.row.style.opacity = '0.4'
      tick()
    }
    const finish = (letGo: boolean) => {
      clearTimeout(hold)
      cancelAnimationFrame(frame)
      const row = start?.row
      const wasHeld = !!at
      if (letGo && wasHeld) look()
      const to = drop
      start?.row.style.removeProperty('opacity')
      start = at = drop = over = null
      if (!wasHeld || !row) return
      setHeld(null)
      // The click that follows letting go isn't a tap on the row.
      justDropped = true
      setTimeout(() => (justDropped = false))
      if (letGo && to) latest.current.onDrop(row.dataset.row!, { spot: to.spot, by: to.by })
    }
    const begin = (target: EventTarget | null, x: number, y: number, touch: boolean) => {
      const row = (target as HTMLElement).closest<HTMLElement>('[data-row]')
      // Only by the row itself, not what a folder such as Library has open; More stays where it is.
      if (!row || row.dataset.row === 'more' || !headOf(row).contains(target as Node)) return false
      start = { row, x, y, touch }
      return true
    }

    const mouseMove = (e: MouseEvent) => {
      if (!start) return
      if (!at && Math.hypot(e.clientX - start.x, e.clientY - start.y) >= SLOP) pickUp()
      if (at) at = { x: e.clientX, y: e.clientY }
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
      if (e.button || e.metaKey || e.ctrlKey || e.shiftKey || !begin(e.target, e.clientX, e.clientY, false)) return
      window.addEventListener('mousemove', mouseMove)
      window.addEventListener('mouseup', mouseUp)
    }

    const touchStart = (e: TouchEvent) => {
      if (e.touches.length > 1) return finish(false)
      if (begin(e.target, e.touches[0].clientX, e.touches[0].clientY, true)) hold = setTimeout(pickUp, HOLD_MS)
    }
    const touchMove = (e: TouchEvent) => {
      if (!start) return
      const { clientX: x, clientY: y } = e.touches[0]
      if (!at) {
        // Moved before it was picked up: a scroll.
        if (Math.hypot(x - start.x, y - start.y) > SLOP) finish(false)
        return
      }
      e.preventDefault()
      e.stopPropagation()
      at = { x, y }
    }
    const touchEnd = (e: TouchEvent) => {
      if (at) e.preventDefault()
      finish(true)
    }
    const cancel = () => finish(false)
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || !at) return
      e.stopPropagation()
      stopMouse()
      finish(false)
    }
    const click = (e: MouseEvent) => {
      if (!justDropped) return
      e.preventDefault()
      e.stopPropagation()
    }
    // A finger held still: on a wide screen that's the way to "Open side by side", on a phone it has no menu.
    const menu = (e: Event) => {
      if (!start?.touch) return
      const still = !at || Math.hypot(at.x - start.x, at.y - start.y) <= SLOP
      if (still && window.innerWidth >= 768 && (e.target as HTMLElement).closest('[data-nav]')) return finish(false)
      e.preventDefault()
      e.stopPropagation()
    }

    el.addEventListener('mousedown', mouseDown)
    el.addEventListener('touchstart', touchStart, { passive: true })
    el.addEventListener('touchmove', touchMove, { passive: false })
    el.addEventListener('touchend', touchEnd)
    el.addEventListener('touchcancel', cancel)
    el.addEventListener('click', click, true)
    el.addEventListener('contextmenu', menu)
    window.addEventListener('keydown', key, true)
    return () => {
      finish(false)
      stopMouse()
      el.removeEventListener('mousedown', mouseDown)
      el.removeEventListener('touchstart', touchStart)
      el.removeEventListener('touchmove', touchMove)
      el.removeEventListener('touchend', touchEnd)
      el.removeEventListener('touchcancel', cancel)
      el.removeEventListener('click', click, true)
      el.removeEventListener('contextmenu', menu)
      window.removeEventListener('keydown', key, true)
    }
  }, [list])

  return held
}
