import { useRef, useState, type ReactNode } from 'react'

const SETTLE_MS = 260
// Letting go past this share of the width, or with a flick faster than this (px/ms), moves to the next day.
const COMMIT_SHARE = 0.25
const FLICK_SPEED = 0.45

interface Pane {
  key: string
  node: ReactNode
}

/**
 * The day view on a touch screen: the day follows the finger sideways, with the day before and after waiting
 * beside it, and letting go far enough (or with a flick) slides the neighbour in. With a mouse it is a plain box.
 * Vertical scrolling is left to the browser. A missing neighbour (still loading) resists the pull instead.
 */
export default function DaySwipe({
  prev,
  current,
  next,
  onStep,
}: {
  prev: Pane | null
  current: Pane
  next: Pane | null
  onStep: (by: -1 | 1) => void
}) {
  const [dx, setDx] = useState(0)
  const [dragging, setDragging] = useState(false)
  const [settling, setSettling] = useState<-1 | 0 | 1 | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const start = useRef<{ x: number; y: number; locked: 'x' | 'y' | null } | null>(null)
  const last = useRef({ x: 0, t: 0, v: 0 })
  const swiped = useRef(false)

  const width = () => box.current?.offsetWidth ?? 360
  const reduce = () => matchMedia('(prefers-reduced-motion: reduce)').matches

  const onTouchStart = (e: React.TouchEvent) => {
    if (settling !== null || e.touches.length > 1) return
    const t = e.touches[0]
    start.current = { x: t.clientX, y: t.clientY, locked: null }
    last.current = { x: t.clientX, t: e.timeStamp, v: 0 }
    swiped.current = false
  }

  const onTouchMove = (e: React.TouchEvent) => {
    const s = start.current
    if (!s) return
    const t = e.touches[0]
    const mx = t.clientX - s.x
    const my = t.clientY - s.y
    if (!s.locked) {
      if (Math.abs(mx) < 10 && Math.abs(my) < 10) return
      s.locked = Math.abs(mx) > Math.abs(my) ? 'x' : 'y'
    }
    if (s.locked !== 'x') return
    swiped.current = true
    const elapsed = e.timeStamp - last.current.t
    if (elapsed > 0) last.current = { x: t.clientX, t: e.timeStamp, v: (t.clientX - last.current.x) / elapsed }
    setDragging(true)
    // With nothing to show on that side yet, the day only gives a little.
    const blocked = (mx > 0 && !prev) || (mx < 0 && !next)
    setDx(blocked ? mx * 0.25 : mx)
  }

  const onTouchEnd = () => {
    const s = start.current
    start.current = null
    setDragging(false)
    if (!s || s.locked !== 'x') return
    const w = width()
    const v = last.current.v
    const by: -1 | 0 | 1 =
      (dx < 0 && next && (dx < -w * COMMIT_SHARE || v < -FLICK_SPEED)) ? 1
      : (dx > 0 && prev && (dx > w * COMMIT_SHARE || v > FLICK_SPEED)) ? -1
      : 0
    if (by === 0) {
      setSettling(0)
      setDx(0)
      return
    }
    if (reduce()) return finish(by)
    setSettling(by)
    setDx(-by * w)
  }

  const finish = (by: -1 | 0 | 1) => {
    setSettling(null)
    setDx(0)
    if (by) onStep(by)
  }

  const panes = [
    prev && { ...prev, at: -1 },
    { ...current, at: 0 },
    next && { ...next, at: 1 },
  ].filter((p): p is Pane & { at: number } => !!p)

  return (
    <div
      ref={box}
      className="-mx-4 overflow-hidden"
      style={{ touchAction: 'pan-y' }}
      onTouchStart={onTouchStart}
      onTouchMove={onTouchMove}
      onTouchEnd={onTouchEnd}
      onTouchCancel={onTouchEnd}
      // A swipe that ends over an event or a free slot is not a tap on it.
      onClickCapture={(e) => {
        if (swiped.current) {
          e.stopPropagation()
          e.preventDefault()
          swiped.current = false
        }
      }}
    >
      <div
        className="relative"
        onTransitionEnd={(e) => {
          if (e.target === e.currentTarget && settling !== null) finish(settling)
        }}
        style={{
          transform: dx ? `translate3d(${dx}px, 0, 0)` : undefined,
          transition: dragging || settling === null ? 'none' : `transform ${SETTLE_MS}ms var(--ease-sheet)`,
          willChange: dragging || settling !== null ? 'transform' : undefined,
        }}
      >
        {/* Keyed by day, so the neighbour that slides in stays mounted as it becomes the day on show. */}
        {panes.map((p) => (
          <div
            key={p.key}
            aria-hidden={p.at !== 0 || undefined}
            inert={p.at !== 0 || undefined}
            className={p.at === 0 ? 'px-4' : 'absolute top-0 w-full px-4'}
            style={p.at === 0 ? undefined : { left: `${p.at * 100}%` }}
          >
            {p.node}
          </div>
        ))}
      </div>
    </div>
  )
}
