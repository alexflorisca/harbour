import clsx from 'clsx'
import { format, parseISO } from 'date-fns'
import { Backdrop, type View } from '@/components/Backdrop'
import { plural } from '@/lib/format'
import type { Day } from './api'
import { dayName } from './dates'
import { load, ridge, things } from './shape'

const near = (days: Day[]) => ridge(days.map(load), 0)
const far = (days: Day[]) =>
  ridge(
    days.map((d) => load(d) * 0.55),
    14,
  )

/**
 * The week ahead as one page of a calendar, bound at the top: a column to each day, and along its foot a line of hills.
 * The fuller the day, the higher the ground, and an open day is flat; the sentence above says the same in words.
 * Today is the first, in the accent colour. A day opens on a tap. The hills may stand `behind` the whole page instead.
 */
export function Ridge({
  days,
  selected,
  behind,
  onOpen,
}: {
  days: Day[]
  selected?: string
  behind?: boolean
  onOpen: (day: string) => void
}) {
  return (
    <div className="harbour on-panel relative h-full animate-fade">
      <div className="absolute inset-x-0 top-[5px] bottom-0 overflow-hidden rounded-xl bg-panel shadow-card">
        <div className="calendar-binding h-[9px]" />
        {!behind && (
          <svg viewBox="0 0 700 100" preserveAspectRatio="none" className="absolute inset-x-0 bottom-0 h-[34px] w-full" aria-hidden>
            <path className="harbour-far" d={far(days)} />
            <path className="harbour-near" d={near(days)} />
          </svg>
        )}
        <div className="absolute inset-x-0 top-[9px] bottom-0 grid grid-cols-7 divide-x divide-line/60">
          {days.map((d, i) => (
            <button
              key={d.day}
              onClick={() => onOpen(d.day)}
              aria-label={`${format(parseISO(d.day), 'EEE d')}, ${dayName(d.day)}, ${things(d) ? plural(things(d), 'thing') : 'open'}`}
              aria-current={d.day === selected || undefined}
              className="press group flex min-w-0 flex-col items-center pt-1.5"
            >
              <span
                className={clsx(
                  'text-[0.6875rem] leading-3',
                  i === 0 ? 'font-medium text-accent' : d.day === selected ? 'font-semibold text-ink' : 'text-muted group-hover:text-ink',
                )}
              >
                {format(parseISO(d.day), 'EEE')}{' '}
              </span>
              <span
                className={clsx(
                  'mt-0.5 grid size-[1.375rem] place-items-center rounded-full text-sm font-semibold tabular-nums',
                  i === 0 ? 'bg-accent text-white' : d.day === selected ? 'bg-accent-soft text-accent' : 'text-ink',
                )}
              >
                {format(parseISO(d.day), 'd')}
              </span>
            </button>
          ))}
        </div>
      </div>
      {days.slice(1).map((d, i) => (
        <span
          key={d.day}
          className="calendar-ring absolute top-0 h-[11px] w-1 -translate-x-1/2 rounded-full"
          style={{ left: `${((i + 1) * 100) / days.length}%` }}
          aria-hidden
        />
      ))}
    </div>
  )
}

/** How many days are on the left. */
const LEFT = 4

/** The same hills behind the whole page, on a wide window: four days on the left and the rest on the right, so that none
 * is behind the list. In a band across the top there's nothing between them. */
export function RidgeBehind({ main, days }: { main: HTMLElement | null; days: Day[] }) {
  const all = [{ from: 0, days, fade: undefined }]
  const split = [
    { from: 0, days: days.slice(0, LEFT), fade: 'linear-gradient(to right, #000 55%, transparent)' },
    { from: LEFT, days: days.slice(LEFT), fade: 'linear-gradient(to left, #000 55%, transparent)' },
  ]
  const parts = (v: View) => (v.top ? all : split).filter((s) => s.days.length)
  return (
    <Backdrop
      main={main}
      horizon={0.84}
      behind={(v) =>
        parts(v).map((s) => (
          <svg
            key={s.from}
            viewBox={`${s.from * 100} 0 ${s.days.length * 100} 100`}
            preserveAspectRatio="none"
            className="absolute"
            style={{
              left: s.from ? v.right : 0,
              width: v.top ? v.w : v.side,
              height: v.top ? 96 : v.h * 0.2,
              bottom: v.h - v.horizon - 1,
              maskImage: s.fade,
            }}
          >
            <path className="backdrop-day-far" d={far(days)} />
            <path className="backdrop-day" d={near(days)} />
          </svg>
        ))
      }
    >
      {(v) =>
        parts(v).map((s) => (
          <div
            key={s.from}
            className="absolute flex text-center text-xs text-muted"
            style={{ left: s.from ? v.right : 0, width: v.top ? v.w : v.side, top: v.horizon + 14 }}
          >
            {s.days.map((d) => (
              <span key={d.day} className="flex-1">
                {format(parseISO(d.day), 'EEE')}{' '}
              </span>
            ))}
          </div>
        ))
      }
    </Backdrop>
  )
}
