import { useEffect, useRef, useState } from 'react'
import type { Task } from '../../api'

/** How far a mouse moves before a click becomes a drag. */
const MOUSE_SLOP = 5
/** How long a finger rests on a task to pick it up, and how far it may stray meanwhile. Sooner or further, it scrolls or swipes. */
const HOLD_MS = 350
const HOLD_SLOP = 7
/** How near a list counts as on it: a finger is wider than the space between two. */
const REACH = 12
/** How far to the right of the mouse the card is, and how close it comes to the sides of the screen. */
const BESIDE = 12
const MARGIN = 8
const EASE = 'cubic-bezier(0.32, 0.72, 0, 1)'

export interface Held {
  task: Task
  /** How many tasks are under it, which go along. */
  under: number
  touch: boolean
  /** Where it was picked up. */
  x: number
  y: number
  /** The list it is over, where letting go would put it. */
  over: string | null
}

/** Puts what is carried at the pointer. Its card is in the middle of a finger or beside the mouse, and stays on the screen. */
export function placeGhost(ghost: HTMLElement | null, x: number, y: number, touch: boolean) {
  const card = ghost?.firstElementChild as HTMLElement | null
  if (!ghost || !card) return
  ghost.style.translate = `${x}px ${y}px`
  const wide = card.offsetWidth
  const left = touch ? x - wide / 2 : x + BESIDE
  const kept = Math.max(MARGIN, Math.min(left, window.innerWidth - wide - MARGIN))
  card.style.left = `${kept - left + (touch ? 0 : BESIDE)}px`
}

const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches

/** The elements of a task's row and of those under it. */
const rowsOf = (area: HTMLElement, ids: string[]) =>
  [...area.querySelectorAll<HTMLElement>('[data-row]')].filter((r) => ids.includes(r.dataset.row!)).flatMap((r) => r.closest('li') ?? [])

/**
 * Picking up a task in `area` and dropping it on a list: with a mouse straight away, with a finger after holding it a
 * moment. Lists are the elements in `pills` with `data-list`, which is only on those the task can go to.
 *
 * `ghost` is what follows the pointer, moved directly so that it keeps up; the caller draws it while a task is held.
 */
export function useDragTask(
  area: HTMLElement | null,
  tasks: Task[],
  { onLift, onDrop, onEnd }: { onLift: () => void; onDrop: (task: Task, list: string) => void; onEnd: (dropped: boolean) => void },
) {
  const [held, setHeld] = useState<Held | null>(null)
  const ghost = useRef<HTMLDivElement>(null)
  const pills = useRef<HTMLDivElement>(null)
  const latest = useRef({ tasks, onLift, onDrop, onEnd })
  useEffect(() => {
    latest.current = { tasks, onLift, onDrop, onEnd }
  })

  useEffect(() => {
    if (!area) return
    let start: { task: Task; x: number; y: number; touch: boolean; target: EventTarget } | null = null
    let at = { x: 0, y: 0 }
    let over: HTMLElement | null = null
    let lifted: HTMLElement[] = []
    let holding = false
    let timer: ReturnType<typeof setTimeout> | undefined
    let flight: Animation | undefined
    let justDropped = false

    const taskAt = (target: EventTarget | null) => {
      const el = target as Element | null
      if (!el?.closest || el.closest('input, textarea')) return
      const id = el.closest('li')?.querySelector<HTMLElement>('[data-row]')?.dataset.row
      // What is under another goes where that goes. A completed one isn't among these.
      return latest.current.tasks.find((t) => t.id === id && !t.parent_id && !t.shared_by)
    }
    const listAt = (x: number, y: number) => {
      let nearest: HTMLElement | null = null
      let least = REACH
      for (const el of pills.current?.querySelectorAll<HTMLElement>('[data-list]') ?? []) {
        const r = el.getBoundingClientRect()
        const far = Math.hypot(Math.max(r.left - x, 0, x - r.right), Math.max(r.top - y, 0, y - r.bottom))
        if (far < least) [nearest, least] = [el, far]
      }
      return nearest
    }
    const follow = (x: number, y: number) => {
      at = { x, y }
      placeGhost(ghost.current, x, y, !!start?.touch)
      const next = listAt(x, y)
      if (next === over) return
      over = next
      setHeld((h) => h && { ...h, over: next?.dataset.list ?? null })
    }
    const pickUp = () => {
      if (!start) return
      // One dropped a moment ago has landed by now.
      flight?.finish()
      holding = true
      const { task, x, y, touch } = start
      const under = latest.current.tasks.filter((t) => t.parent_id === task.id)
      lifted = rowsOf(area, [task.id, ...under.map((t) => t.id)])
      lifted.forEach((el) => (el.dataset.lifted = ''))
      document.documentElement.dataset.holdingTask = ''
      latest.current.onLift()
      at = { x, y }
      setHeld({ task, under: under.length, touch, x, y, over: null })
    }
    const settle = (dropped: boolean) => {
      flight = undefined
      lifted.forEach((el) => delete el.dataset.lifted)
      lifted = []
      setHeld(null)
      latest.current.onEnd(dropped)
    }
    const finish = (drop: boolean) => {
      clearTimeout(timer)
      stopListening()
      const was = start
      const list = drop ? over : null
      start = over = null
      if (!holding || !was) return
      holding = false
      delete document.documentElement.dataset.holdingTask
      // The click that follows letting go isn't a tap on the task.
      justDropped = true
      setTimeout(() => (justDropped = false))
      // Into the list, or back to where it came from.
      const home = (list ?? lifted[0])?.getBoundingClientRect()
      if (list) {
        // On a list of its own the row goes now, and in All it is shown on the other list.
        lifted.forEach((el) => delete el.dataset.lifted)
        latest.current.onDrop(was.task, list.dataset.list!)
      }
      const card = ghost.current
      if (!card || !home?.height || still()) return settle(!!list)
      const to = list ? `${home.left + home.width / 2}px ${home.top + home.height / 2}px` : `${was.x}px ${was.y}px`
      flight = card.animate(
        [
          { translate: `${at.x}px ${at.y}px`, scale: 1, opacity: 1 },
          { translate: to, scale: list ? 0.2 : 1, opacity: list ? 0 : 0.6 },
        ],
        { duration: list ? 260 : 300, easing: EASE, fill: 'forwards' },
      )
      flight.onfinish = () => settle(!!list)
    }

    const mouseMove = (e: MouseEvent) => {
      if (!start) return
      if (!holding && Math.hypot(e.clientX - start.x, e.clientY - start.y) >= MOUSE_SLOP) pickUp()
      if (holding) follow(e.clientX, e.clientY)
    }
    const mouseUp = () => finish(true)
    const mouseDown = (e: MouseEvent) => {
      if (e.button || e.metaKey || e.ctrlKey || e.shiftKey) return
      const task = taskAt(e.target)
      if (!task) return
      start = { task, x: e.clientX, y: e.clientY, touch: false, target: e.target! }
      window.addEventListener('mousemove', mouseMove)
      window.addEventListener('mouseup', mouseUp)
    }

    const touchStart = (e: TouchEvent) => {
      if (e.touches.length > 1) return finish(false)
      const task = taskAt(e.target)
      if (!task) return
      const t = e.touches[0]
      start = { task, x: t.clientX, y: t.clientY, touch: true, target: e.target! }
      // On what was touched, as a touch stays with it even if its row leaves the page.
      start.target.addEventListener('touchmove', touchMove as EventListener, { passive: false })
      start.target.addEventListener('touchend', touchEnd as EventListener)
      start.target.addEventListener('touchcancel', cancel)
      timer = setTimeout(pickUp, HOLD_MS)
    }
    const touchMove = (e: TouchEvent) => {
      if (!start) return
      const t = e.touches[0]
      if (!holding) {
        if (Math.hypot(t.clientX - start.x, t.clientY - start.y) > HOLD_SLOP) finish(false)
        return
      }
      // Held: the page mustn't scroll under it, nor the row swipe.
      e.preventDefault()
      e.stopPropagation()
      follow(t.clientX, t.clientY)
    }
    const touchEnd = (e: TouchEvent) => {
      if (holding) e.preventDefault()
      finish(true)
    }
    const cancel = () => finish(false)

    function stopListening() {
      window.removeEventListener('mousemove', mouseMove)
      window.removeEventListener('mouseup', mouseUp)
      start?.target.removeEventListener('touchmove', touchMove as EventListener)
      start?.target.removeEventListener('touchend', touchEnd as EventListener)
      start?.target.removeEventListener('touchcancel', cancel)
    }
    const key = (e: KeyboardEvent) => {
      if (!holding) return
      // Nothing else is done meanwhile.
      e.stopPropagation()
      e.preventDefault()
      if (e.key !== 'Escape') return
      e.stopPropagation()
      finish(false)
    }
    const click = (e: MouseEvent) => {
      if (!justDropped) return
      e.preventDefault()
      e.stopPropagation()
    }
    // A long press would open the phone's own menu, and a link would be dragged by itself.
    const menu = (e: Event) => start?.touch && e.preventDefault()
    const native = (e: Event) => taskAt(e.target) && e.preventDefault()
    // Safari only lets a touch be held back when something was listening before it began.
    const ready = () => {}

    area.addEventListener('mousedown', mouseDown)
    area.addEventListener('touchstart', touchStart, { passive: true })
    area.addEventListener('touchmove', ready, { passive: false })
    area.addEventListener('contextmenu', menu)
    area.addEventListener('dragstart', native)
    window.addEventListener('click', click, true)
    window.addEventListener('keydown', key, true)
    window.addEventListener('blur', cancel)
    return () => {
      finish(false)
      flight?.finish()
      area.removeEventListener('mousedown', mouseDown)
      area.removeEventListener('touchstart', touchStart)
      area.removeEventListener('touchmove', ready)
      area.removeEventListener('contextmenu', menu)
      area.removeEventListener('dragstart', native)
      window.removeEventListener('click', click, true)
      window.removeEventListener('keydown', key, true)
      window.removeEventListener('blur', cancel)
    }
  }, [area])

  return { held, ghost, pills }
}
