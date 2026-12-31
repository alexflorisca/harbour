import clsx from 'clsx'
import { addDays, format, parseISO } from 'date-fns'
import { Moon } from 'lucide-react'
import { type Day } from './api'
import { level, type Level, things } from './shape'
import { WEEKS, iso } from './dates'
import { row } from '@/lib/rows'

const SHADES: Record<Level, string> = {
  0: 'bg-raised/70 text-muted',
  1: 'bg-accent-soft text-ink',
  2: 'bg-accent/35 text-ink',
  3: 'bg-accent/60 text-ink',
}

/** Six weeks of days, each shaded by how full it is. */
export function Weeks({
  start,
  byDay,
  today,
  selected,
  loading,
  onPick,
}: {
  start: string
  byDay: Map<string, Day>
  today: string
  selected: string
  loading: boolean
  onPick: (day: string) => void
}) {
  const first = parseISO(start)
  return (
    <div role="grid" aria-label="How full each day is" className="grid grid-cols-7 gap-1.5">
      {['M', 'T', 'W', 'T', 'F', 'S', 'S'].map((l, n) => (
        <span key={n} aria-hidden className="pb-0.5 text-center text-2xs font-medium text-faint">
          {l}
        </span>
      ))}
      {Array.from({ length: WEEKS }, (_, w) => (
        <div key={w} role="row" className="contents">
          {Array.from({ length: 7 }, (_, d7) => {
            const n = w * 7 + d7
            const date = addDays(first, n)
            const key = iso(date)
            const d = byDay.get(key)
            const past = key < today
            const clearDay = d?.clear.includes('day')
            const label = `${key === today ? 'Today, ' : ''}${format(date, 'EEEE d MMMM')}${d ? `: ${describe(d)}` : ''}`
            return (
              <button
                key={key}
                {...row()}
                role="gridcell"
                aria-label={label}
                aria-selected={key === selected}
                onClick={() => onPick(key)}
                style={{ animationDelay: `${Math.floor(n / 7) * 30}ms` }}
                className={clsx(
                  'press row-card flex aspect-square animate-fade md:aspect-[3/2] flex-col items-center justify-center rounded-xl text-xs tabular-nums transition',
                  loading || !d
                    ? 'bg-raised/50 text-faint'
                    : clearDay
                      ? 'border border-dashed border-accent/60 text-muted'
                      : SHADES[level(d)],
                  past && 'past',
                  key === today && key !== selected && 'outline-1 -outline-offset-4 outline-current',
                  key === selected && 'ring-2 ring-accent ring-offset-2 ring-offset-panel',
                )}
              >
                {date.getDate() === 1 && (
                  <span className="absolute top-0.5 text-[0.5625rem] font-semibold tracking-wide uppercase">{format(date, 'MMM')}</span>
                )}
                <span className={clsx(key === today && 'font-bold')}>{date.getDate()}</span>
                {d && things(d) > 0 && <span aria-hidden className="absolute bottom-1 size-1 rounded-full bg-current opacity-75" />}
                {d?.clear.includes('evening') && !clearDay && <Moon size={9} className="absolute top-1 right-1 opacity-70" />}
              </button>
            )
          })}
        </div>
      ))}
    </div>
  )
}

function describe(d: Day): string {
  if (d.clear.includes('day')) return 'kept clear'
  const n = d.events.length + d.tasks.length + d.reminders.length
  return ['nothing planned', 'light', 'busy', 'full'][level(d)] + (n ? `, ${n === 1 ? 'one thing' : `${n} things`}` : '')
}

export function Legend() {
  return (
    <div aria-hidden className="mt-3 flex items-center justify-end gap-1.5 text-2xs text-faint">
      Open
      {([0, 1, 2, 3] as Level[]).map((l) => (
        <span key={l} className={clsx('size-2.5 rounded-[4px]', SHADES[l])} />
      ))}
      Full
    </div>
  )
}
