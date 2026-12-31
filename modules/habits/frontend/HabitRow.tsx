import clsx from 'clsx'
import { addDays, format, parseISO } from 'date-fns'
import { Check, ChevronDown } from 'lucide-react'
import { useState } from 'react'
import Collapse from '@/components/Collapse'
import { row } from '@/lib/rows'
import { plural } from '@/lib/format'
import { saysYear } from '@/lib/year'
import { type Habit, type HabitFields } from './api'
import { HabitForm } from './HabitForm'
import { iso, monday } from './progress'
import { cueLine, daysAt, timesOf, type Time } from './times'
import { WholeTime } from './WholeTime'

/** A habit on one line, with its week as seven dots. One done several times a day has a row, and its own ticks, for each. Tapped, it opens to this week's days, to fill in, and all the time since it was started. */
export function HabitRow({
  habit: h,
  today,
  time,
  open,
  onToggleOpen,
  onDay,
  onSave,
  onStop,
  onDelete,
}: {
  habit: Habit
  today: string
  time: Time
  open: boolean
  onToggleOpen: () => void
  onDay: (day: string) => void
  onSave: (fields: HabitFields) => Promise<void>
  onStop: () => void
  onDelete: () => void
}) {
  const [editing, setEditing] = useState(false)
  const several = timesOf(h).length > 1
  const done = new Set(daysAt(h, time))
  const doneToday = done.has(today)
  const week = Array.from({ length: 7 }, (_, i) => addDays(monday(parseISO(today)), i))
  const started = format(parseISO(h.started), saysYear(parseISO(h.started), parseISO(today)) ? 'd MMMM yyyy' : 'd MMMM')
  const thisWeek = week.filter((d) => done.has(iso(d))).length

  return (
    <li data-habit={h.id}>
      <div className="flex items-center gap-3.5 py-3">
        <button
          onClick={() => onDay(today)}
          aria-pressed={doneToday}
          aria-label={`${h.name}${several ? `, ${time}` : ''}: done today`}
          className={clsx(
            'press grid size-9 shrink-0 place-items-center rounded-full border-2 transition',
            doneToday ? 'border-accent bg-accent text-white' : 'border-faint hover:border-accent',
          )}
        >
          {doneToday && <Check size={17} strokeWidth={3} className="animate-tick" />}
        </button>
        <button
          {...row({ x: () => onDay(today) })}
          onClick={onToggleOpen}
          aria-expanded={open}
          className="group flex min-w-0 flex-1 items-center gap-2 text-left"
        >
          <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1.5">
            {/* With large text the dots go under the name, or it would have a word to a line. */}
            <span className="min-w-0 flex-1 basis-32">
              <span className="block font-medium text-pretty">{h.name}</span>
              {h.cue && <span className="block text-[0.8125rem] text-pretty text-muted">{cueLine(h.cue)}</span>}
            </span>
            <span role="img" aria-label={`${thisWeek} of ${h.per_week} this week`} className="flex shrink-0 gap-1">
              {week.map((d) => (
                <span
                  key={iso(d)}
                  className={clsx(
                    'size-2 rounded-full transition-colors',
                    done.has(iso(d)) ? 'bg-accent' : iso(d) > today ? 'bg-raised' : 'bg-line',
                  )}
                />
              ))}
            </span>
          </span>
          <ChevronDown
            size={16}
            className={clsx('shrink-0 text-muted transition duration-300 ease-spring group-hover:text-ink', open && 'rotate-180')}
          />
        </button>
      </div>

      <Collapse open={open}>
        <div className="pb-4">
          <div className="mb-3 grid grid-cols-7 gap-1">
            {week.map((d) => {
              const day = iso(d)
              const future = day > today
              const ticked = done.has(day)
              return (
                <button
                  key={day}
                  disabled={future}
                  onClick={() => onDay(day)}
                  aria-pressed={ticked}
                  aria-label={`${format(d, 'EEEE')}${ticked ? ', done' : ''}`}
                  className="group flex flex-col items-center gap-1 py-0.5 disabled:opacity-40"
                >
                  <span className={clsx('text-[0.625rem] font-medium uppercase', day === today ? 'text-accent' : 'text-faint')}>
                    {format(d, 'EEEEE')}
                  </span>
                  <span
                    className={clsx(
                      'grid size-6 place-items-center rounded-full transition',
                      ticked ? 'bg-accent text-white' : 'border border-faint group-enabled:group-hover:border-accent',
                      day === today && !ticked && 'border-accent/60',
                    )}
                  >
                    {ticked && <Check size={12} strokeWidth={3} />}
                  </span>
                </button>
              )
            })}
          </div>
          <p className="text-[0.8125rem] font-medium">
            {thisWeek} of {h.per_week} this week
          </p>
          <WholeTime habit={h} today={today} />
          <p className="mt-2 text-xs text-muted">
            {h.total
              ? `${several ? 'All done on' : 'Done'} ${several ? plural(h.total, 'day') : h.total === 1 ? 'once' : `${h.total} times`} since ${started}.`
              : `Added ${started}.`}
          </p>
          <div className="mt-3 flex gap-2">
            <button onClick={() => setEditing(true)} className="btn-outline btn-small">
              Edit
            </button>
            <button onClick={onStop} className="btn-text btn-small">
              Stop tracking
            </button>
            <button onClick={onDelete} className="btn-text btn-small">
              Delete
            </button>
          </div>
        </div>
      </Collapse>
      {editing && (
        <HabitForm
          initial={h}
          onSave={async (fields) => {
            await onSave(fields)
            setEditing(false)
          }}
          onCancel={() => setEditing(false)}
        />
      )}
    </li>
  )
}
