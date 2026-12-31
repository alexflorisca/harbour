import clsx from 'clsx'
import { format, parseISO } from 'date-fns'
import { plural } from '@/lib/format'
import type { Day } from './api'
import { dayName } from './dates'
import { load, ridge, things } from './shape'

/**
 * The week ahead as one page of a calendar, bound at the top: a column to each day, and along its foot a line of hills.
 * The fuller the day, the higher the ground, and an open day is flat; the sentence above says the same in words.
 * Today is the first, in the accent colour. A day opens on a tap.
 */
export function Ridge({ days, selected, onOpen }: { days: Day[]; selected?: string; onOpen: (day: string) => void }) {
  return (
    <div className="harbour on-panel relative h-full animate-fade">
      <div className="absolute inset-x-0 top-[5px] bottom-0 overflow-hidden rounded-xl bg-panel shadow-card">
        <div className="calendar-binding h-[9px]" />
        <svg viewBox="0 0 700 100" preserveAspectRatio="none" className="absolute inset-x-0 bottom-0 h-[34px] w-full" aria-hidden>
          <path
            className="harbour-far"
            d={ridge(
              days.map((d) => load(d) * 0.55),
              14,
            )}
          />
          <path className="harbour-near" d={ridge(days.map(load), 0)} />
        </svg>
        <div className="absolute inset-x-0 top-[9px] bottom-0 grid grid-cols-7 divide-x divide-line/60">
          {days.map((d, i) => (
            <button
              key={d.day}
              onClick={() => onOpen(d.day)}
              aria-label={`${dayName(d.day)}, ${things(d) ? plural(things(d), 'thing') : 'open'}`}
              aria-current={d.day === selected || undefined}
              className="press group flex min-w-0 flex-col items-center pt-1.5"
            >
              <span
                className={clsx(
                  'text-[0.6875rem] leading-3',
                  i === 0 ? 'font-medium text-accent' : d.day === selected ? 'font-semibold text-ink' : 'text-muted group-hover:text-ink',
                )}
              >
                {format(parseISO(d.day), 'EEE')}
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
