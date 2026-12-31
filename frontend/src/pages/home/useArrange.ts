import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent as ReactPointerEvent } from 'react'

/** How far a tile is pulled before it comes loose. */
const SLOP = 5
const MOVE = { duration: 300, easing: 'cubic-bezier(.32,.72,0,1)' }

/**
 * Tiles in a grid (`data-button`, directly inside `grid`) put in order by dragging them, or with the arrow keys. The
 * others make room as one passes over them, and `onChange` gets the order when it's let go.
 */
export function useArrange(ids: string[], onChange: (ids: string[]) => void) {
  const grid = useRef<HTMLDivElement>(null)
  const [drag, setDrag] = useState<{ id: string; order: string[]; x: number; y: number } | null>(null)
  const order = drag?.order ?? ids
  const tiles = () => [...(grid.current?.querySelectorAll<HTMLElement>(':scope > [data-button]') ?? [])]

  // Where each tile was, for sliding from there. Offsets, as they don't change while a tile is on its way.
  const was = useRef(new Map<string, { x: number; y: number }>())
  useLayoutEffect(() => {
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches
    for (const el of tiles()) {
      const id = el.dataset.button!
      const before = was.current.get(id)
      const at = { x: el.offsetLeft, y: el.offsetTop }
      was.current.set(id, at)
      if (drag?.id === id) {
        // It follows the pointer from wherever the order has put it.
        el.style.transform = `translate(${drag.x - at.x}px, ${drag.y - at.y}px) scale(1.06)`
        continue
      }
      const from = el.style.transform || (before && `translate(${before.x - at.x}px, ${before.y - at.y}px)`)
      el.style.transform = ''
      const moved = before && (before.x !== at.x || before.y !== at.y)
      if (from && !still && (moved || from.includes('scale'))) el.animate({ transform: [from, 'none'] }, MOVE)
    }
  })

  const start = (e: ReactPointerEvent, id: string) => {
    const el = tiles().find((t) => t.dataset.button === id)
    if (!el || !grid.current || e.button !== 0) return
    const grab = { x: e.clientX - el.offsetLeft, y: e.clientY - el.offsetTop }
    const top = grid.current.getBoundingClientRect().top
    let current = ids
    let loose = false

    const onMove = (ev: PointerEvent) => {
      if (ev.pointerId !== e.pointerId || !grid.current) return
      if (!loose && Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) < SLOP) return
      loose = true
      // The page may have scrolled under it.
      const x = ev.clientX - grab.x
      const y = ev.clientY - grab.y + top - grid.current.getBoundingClientRect().top
      const middle = { x: x + el.offsetWidth / 2, y: y + el.offsetHeight / 2 }
      const over = tiles().find(
        (t) =>
          middle.x >= t.offsetLeft &&
          middle.x < t.offsetLeft + t.offsetWidth &&
          middle.y >= t.offsetTop &&
          middle.y < t.offsetTop + t.offsetHeight,
      )
      if (over && over.dataset.button !== id) current = moved(current, id, current.indexOf(over.dataset.button!))
      setDrag({ id, order: current, x, y })
    }
    const stop = (ev?: Event) => {
      if (ev instanceof PointerEvent && ev.pointerId !== e.pointerId) return
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', stop)
      window.removeEventListener('pointercancel', stop)
      if (!loose) return
      setDrag(null)
      if (current.join() !== ids.join()) onChange(current)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', stop)
    window.addEventListener('pointercancel', stop)
  }

  const handle = (id: string) => ({
    onPointerDown: (e: ReactPointerEvent) => start(e, id),
    onKeyDown: (e: KeyboardEvent) => {
      const by = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -4, ArrowDown: 4 }[e.key]
      if (!by || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return
      e.preventDefault()
      e.stopPropagation()
      const to = ids.indexOf(id) + by
      if (to >= 0 && to < ids.length) onChange(moved(ids, id, to))
    },
  })

  return { grid, order, dragging: drag?.id ?? null, handle }
}

function moved(ids: string[], id: string, to: number): string[] {
  const next = ids.filter((x) => x !== id)
  next.splice(to, 0, id)
  return next
}
