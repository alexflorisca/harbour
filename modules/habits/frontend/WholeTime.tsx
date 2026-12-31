import clsx from 'clsx'
import { format, parseISO } from 'date-fns'
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { saysYear } from '@/lib/year'
import type { Habit } from './api'
import { weeksOf, type Week } from './progress'

const SHADES: Record<Week['level'], string> = {
  0: 'bg-raised',
  1: 'bg-accent/20',
  2: 'bg-accent/40',
  3: 'bg-accent/65',
  4: 'bg-accent',
}

/** Half a year. */
const PER_ROW = 26

/**
 * A habit since it was started, small under its week: a square for each week, darker the nearer it came to the aim.
 * This week's has a ring. Pointing at one, tapping it or sliding a finger along them says how many days it had.
 */
export function WholeTime({ habit: h, today }: { habit: Habit; today: string }) {
  const weeks = weeksOf(h, today)
  const last = weeks.length - 1
  const [picked, setPicked] = useState<number | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const squares = useRef<HTMLDivElement>(null)

  // Left open by a tap, until one somewhere else.
  const open = picked !== null
  useEffect(() => {
    if (!open) return
    const away = (e: Event) => !box.current?.contains(e.target as Node) && setPicked(null)
    document.addEventListener('pointerdown', away)
    return () => document.removeEventListener('pointerdown', away)
  }, [open])

  // In its first week, the days above are the whole of it.
  if (weeks.length < 2) return null

  const rows = Math.ceil(weeks.length / PER_ROW)
  const words = (i: number) => {
    const w = weeks[i]
    const from = parseISO(w.from)
    const when = i === last ? 'this week' : `week of ${format(from, saysYear(from, parseISO(today)) ? 'd MMMM yyyy' : 'd MMMM')}`
    return [`${+w.done.toFixed(1)} of ${h.per_week}`, i === last ? ` ${when}` : `, ${when}`]
  }

  /** The square under the pointer, or the nearest to it: they are smaller than a fingertip. */
  const point = (e: PointerEvent) => {
    const at = squares.current!.getBoundingClientRect()
    const within = (part: number, count: number) => Math.max(0, Math.min(count - 1, Math.floor(part * count)))
    const i = within((e.clientY - at.top) / at.height, rows) * PER_ROW + within((e.clientX - at.left) / at.width, PER_ROW)
    setPicked(i <= last ? i : e.pointerType === 'mouse' ? null : last)
  }

  const onKeyDown = (e: KeyboardEvent) => {
    const from = picked ?? last
    const to = { ArrowLeft: from - 1, ArrowRight: from + 1, ArrowUp: from - PER_ROW, ArrowDown: from + PER_ROW, Home: 0, End: last }[e.key]
    if (to === undefined || e.metaKey || e.ctrlKey || e.altKey) return
    // Past the first or the last week the arrows go on to what's around it.
    if (to < 0 || to > last) return
    e.preventDefault()
    setPicked(to)
  }

  const across = picked === null ? 0 : (((picked % PER_ROW) + 0.5) / PER_ROW) * 100
  return (
    <div
      ref={box}
      role="slider"
      tabIndex={0}
      aria-label="Weeks since it was started"
      aria-valuemin={1}
      aria-valuemax={weeks.length}
      aria-valuenow={(picked ?? last) + 1}
      aria-valuetext={words(picked ?? last).join('')}
      onPointerDown={point}
      onPointerMove={point}
      onPointerLeave={(e) => e.pointerType === 'mouse' && setPicked(null)}
      onPointerCancel={() => setPicked(null)}
      onKeyDown={onKeyDown}
      onBlur={() => setPicked(null)}
      className="relative mt-1 max-w-md touch-pan-y rounded-md py-2 select-none"
    >
      <div ref={squares} className="relative grid grid-cols-[repeat(26,minmax(0,1fr))] gap-[3px]">
        {weeks.map((w, i) => (
          <span
            key={w.from}
            className={clsx(
              'aspect-square rounded-[3px] transition-colors duration-500',
              SHADES[w.level],
              i === picked ? 'ring-2 ring-ink ring-inset' : i === last && 'ring-1 ring-accent/60 ring-inset',
            )}
          />
        ))}
        {picked !== null && (
          // As far along itself as its square is along the row, so it never leaves the card.
          <span
            aria-hidden
            className="pointer-events-none absolute z-10 mb-1.5 animate-fade popover px-2.5 py-1 text-xs whitespace-nowrap text-muted"
            style={{
              left: `${across}%`,
              bottom: `${100 - (Math.floor(picked / PER_ROW) / rows) * 100}%`,
              translate: `${-across}%`,
            }}
          >
            <b className="font-semibold text-ink">{words(picked)[0]}</b>
            {words(picked)[1]}
          </span>
        )}
      </div>
    </div>
  )
}
