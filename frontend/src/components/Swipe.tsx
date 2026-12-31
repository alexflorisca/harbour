import clsx from 'clsx'
import { Check } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'

// How far a row must travel, as a share of its width, for letting go to tick it; a flick ticks from less.
const TICK_SHARE = 0.4
const TICK_MIN = 96
const TICK_MAX = 180
// A flick this fast (px per ms) in a direction counts as meaning it, however far the row has moved.
const FLING = 0.5
const ACTION_WIDTH = 84
// Past the action buttons the row still moves, at this share of the finger's travel, so it never stops dead.
const RUBBER = 0.25
// Fast to start so the row carries the finger's speed, then a long soft landing, as native lists settle.
const SETTLE_EASE = 'cubic-bezier(0.2, 0.9, 0.3, 1)'
const FOLD_EASE = 'cubic-bezier(0.4, 0, 0.2, 1)'
const SETTLE_MS = 280
const FOLD_MS = 240

/**
 * A row that can be swiped on touch screens: right to tick it off, left to show action buttons (snooze, trash).
 * With a mouse it is a plain row. Vertical scrolling is left to the browser.
 *
 * While the finger is down the row is moved directly, frame by frame, without re-rendering, so it stays under the
 * finger. Letting go carries on at the finger's speed: past the tick point, or with a flick, the row slides off.
 *
 * With `collapseOnTick`, a tick slides the row off and folds it away. It stays folded while the row is done,
 * and comes back if the tick is undone or fails, which turns `collapseOnTick` true again.
 */
export function Swipe({
  children,
  onTick,
  collapseOnTick = false,
  snooze,
  className,
  wrapperClassName,
  dataRow,
}: {
  children: ReactNode
  onTick?: () => void
  collapseOnTick?: boolean
  snooze?: { label: string; onClick: (button: HTMLElement) => void; danger?: boolean }[]
  className?: string
  wrapperClassName?: string
  /** Set as the row's `data-item-row`, for finding it in the page. */
  dataRow?: string
}) {
  // Which side is uncovered, if any: drawn only while the row is away from rest.
  const [side, setSide] = useState<'tick' | 'actions' | null>(null)
  const [open, setOpen] = useState(false)
  const [phase, setPhase] = useState<'idle' | 'sliding' | 'folding' | 'ticked'>('idle')
  const item = useRef<HTMLLIElement>(null)
  const row = useRef<HTMLDivElement>(null)
  const tickBg = useRef<HTMLDivElement>(null)
  const folded = phase === 'folding' || (phase === 'ticked' && !collapseOnTick)
  // While a tick slides the row off and folds it, the finger has nothing to take hold of.
  const leaving = phase === 'sliding' || phase === 'folding'
  const actionsWidth = ACTION_WIDTH * (snooze?.length ?? 0)
  const start = useRef<{ x: number; y: number; base: number; locked: 'x' | 'y' | null } | null>(null)
  const motion = useRef({ x: 0, t: 0, v: 0 })
  const offset = useRef(0)
  const frame = useRef(0)
  const anim = useRef<Animation | null>(null)

  const tickAt = () => Math.min(TICK_MAX, Math.max(TICK_MIN, (row.current?.offsetWidth ?? 400) * TICK_SHARE))

  /** Puts the row at `x` straight away, and marks the tick side as armed once a release there would tick. */
  const place = (x: number) => {
    offset.current = x
    const el = row.current
    if (!el) return
    el.style.transform = x ? `translate3d(${x}px, 0, 0)` : ''
    const bg = tickBg.current
    if (bg) bg.dataset.armed = String(x >= tickAt())
  }

  /** Moves the row to `to`, carrying on from where it is now, then calls `done`. */
  const glide = (to: number, ms: number, easing: string, done?: () => void) => {
    const el = row.current
    anim.current?.cancel()
    const from = offset.current
    place(to)
    if (!el || from === to) return done?.()
    const a = el.animate([{ transform: `translate3d(${from}px, 0, 0)` }, { transform: `translate3d(${to}px, 0, 0)` }], {
      duration: ms,
      easing,
    })
    anim.current = a
    a.onfinish = () => {
      anim.current = null
      done?.()
    }
  }

  const settle = (to: number) => glide(to, SETTLE_MS, SETTLE_EASE, () => to === 0 && setSide(null))

  const onTouchStart = (e: React.TouchEvent) => {
    const t = e.touches[0]
    // Caught mid-glide, the row stops where it is and the finger takes it from there.
    const a = anim.current
    if (a && row.current) {
      const now = new DOMMatrixReadOnly(getComputedStyle(row.current).transform).m41
      a.cancel()
      anim.current = null
      place(now)
    }
    start.current = { x: t.clientX, y: t.clientY, base: offset.current, locked: null }
    motion.current = { x: t.clientX, t: e.timeStamp, v: 0 }
  }
  const onTouchMove = (e: React.TouchEvent) => {
    const s = start.current
    if (!s || leaving) return
    const t = e.touches[0]
    const mx = t.clientX - s.x
    const my = t.clientY - s.y
    if (!s.locked) {
      if (Math.abs(mx) < 8 && Math.abs(my) < 8) return
      s.locked = Math.abs(mx) > Math.abs(my) ? 'x' : 'y'
    }
    if (s.locked !== 'x') return
    // Speed is smoothed over the last few moves, so one uneven event doesn't decide what a release does.
    const m = motion.current
    const elapsed = e.timeStamp - m.t
    if (elapsed > 0) motion.current = { x: t.clientX, t: e.timeStamp, v: 0.6 * ((t.clientX - m.x) / elapsed) + 0.4 * m.v }
    let x = s.base + mx
    if (x > 0 && !onTick) x = 0
    if (x < 0) {
      if (!snooze) x = 0
      else if (x < -actionsWidth) x = -actionsWidth + (x + actionsWidth) * RUBBER
    }
    const nextSide = x > 0 ? 'tick' : x < 0 ? 'actions' : null
    if (nextSide && nextSide !== side) setSide(nextSide)
    cancelAnimationFrame(frame.current)
    frame.current = requestAnimationFrame(() => place(x))
  }
  const onTouchEnd = () => {
    const s = start.current
    start.current = null
    if (!s || s.locked !== 'x' || leaving) return
    cancelAnimationFrame(frame.current)
    const x = offset.current
    const v = motion.current.v
    const ticking = !!onTick && x > 0 && (x >= tickAt() || (v > FLING && x > 24)) && v > -FLING
    if (ticking) {
      setOpen(false)
      if (!collapseOnTick) {
        settle(0)
        onTick!()
        return
      }
      // The row leaves at the finger's speed, within limits that keep it from looking abrupt or sluggish.
      const width = row.current?.offsetWidth ?? 400
      const ms = Math.round(Math.min(300, Math.max(140, (width - x) / Math.max(v, 1))))
      setPhase('sliding')
      glide(width, ms, 'cubic-bezier(0.25, 1, 0.5, 1)')
      // The fold starts as the slide eases off, so the two read as one movement.
      setTimeout(() => {
        const el = item.current
        // The style below holds the folded end state; the animation plays over it from the row's full height.
        el?.animate(
          [
            { height: `${el.offsetHeight}px`, opacity: 1 },
            { height: '0px', opacity: 0 },
          ],
          { duration: FOLD_MS, easing: FOLD_EASE },
        )
        setPhase('folding')
      }, ms * 0.6)
      setTimeout(
        () => {
          setPhase('ticked')
          place(0)
          setSide(null)
          onTick!()
        },
        ms * 0.6 + FOLD_MS,
      )
      return
    }
    const opening = !!snooze && x < 0 && (v < -FLING || (x <= -actionsWidth / 2 && v < FLING))
    setOpen(opening)
    settle(opening ? -actionsWidth : 0)
  }
  const close = () => {
    setOpen(false)
    settle(0)
  }

  useEffect(() => () => cancelAnimationFrame(frame.current), [])

  return (
    <li
      ref={item}
      data-item-row={dataRow}
      aria-hidden={folded || undefined}
      style={folded ? { height: 0, opacity: 0 } : undefined}
      className={clsx('relative rounded-lg', (side || open || folded) && 'overflow-hidden', wrapperClassName)}
    >
      {side === 'tick' && (
        <div
          ref={tickBg}
          className="group/tick absolute inset-0 flex items-center bg-accent/55 pl-5 text-white transition-colors duration-150 data-[armed=true]:bg-accent"
        >
          <Check
            size={20}
            strokeWidth={3}
            className="scale-75 opacity-70 transition duration-200 ease-out group-data-[armed=true]/tick:scale-110 group-data-[armed=true]/tick:opacity-100"
          />
        </div>
      )}
      {snooze && side === 'actions' && (
        <div className="absolute inset-y-0 right-0 flex items-stretch" style={{ width: actionsWidth }}>
          {snooze.map((a) => (
            <button
              key={a.label}
              onClick={(e) => {
                close()
                a.onClick(e.currentTarget)
              }}
              className={clsx('flex-1 text-xs font-medium', a.danger ? 'bg-danger text-white' : 'bg-raised text-ink odd:bg-line')}
            >
              {a.label}
            </button>
          ))}
        </div>
      )}
      <div
        ref={row}
        onTouchStart={onTouchStart}
        onTouchMove={onTouchMove}
        onTouchEnd={onTouchEnd}
        onTouchCancel={onTouchEnd}
        onClickCapture={(e) => {
          if (open) {
            e.stopPropagation()
            e.preventDefault()
            close()
          }
        }}
        // The row needs a solid background only while it is moved, to cover what's behind it.
        style={{ background: side ? 'var(--panel)' : undefined, touchAction: 'pan-y', willChange: side ? 'transform' : undefined }}
        className={clsx('relative', className)}
      >
        {children}
      </div>
    </li>
  )
}

/** ISO dates for the snooze buttons. */
export function snoozeDates(): { tomorrow: string; nextWeek: string } {
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  const t = new Date()
  const tomorrow = new Date(t.getFullYear(), t.getMonth(), t.getDate() + 1)
  // Next Monday, or the Monday after if today is Sunday.
  const nextWeek = new Date(t.getFullYear(), t.getMonth(), t.getDate() + ((8 - t.getDay()) % 7 || 7))
  return { tomorrow: iso(tomorrow), nextWeek: iso(nextWeek) }
}
