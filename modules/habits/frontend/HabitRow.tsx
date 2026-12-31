import clsx from 'clsx'
import { addDays, format, parseISO, startOfWeek } from 'date-fns'
import { Check } from 'lucide-react'
import { useState } from 'react'
import Collapse from '@/components/Collapse'
import { row } from '@/lib/rows'
import { plural } from '@/lib/format'
import { type Habit, type HabitFields } from './api'
import { HabitForm } from './HabitForm'
import { cueLine, daysAt, timesOf, type Time } from './times'

export const WEEKS = 12
export const iso = (d: Date) => format(d, 'yyyy-MM-dd')
export const monday = (d: Date) => startOfWeek(d, { weekStartsOn: 1 })
/** The first day the page shows. */
export const firstDay = (today: Date) => iso(addDays(monday(today), -7 * (WEEKS - 1)))

/** A habit on one line, with its week as seven dots. One done several times a day has a row, and its own ticks, for each. Tapped, it opens to days that can be filled in and its last weeks. */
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
            doneToday ? 'border-accent bg-accent text-white' : 'border-line hover:border-accent',
          )}
        >
          {doneToday && <Check size={17} strokeWidth={3} className="animate-tick" />}
        </button>
        <button
          {...row({ x: () => onDay(today) })}
          onClick={onToggleOpen}
          aria-expanded={open}
          className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1.5 text-left"
        >
          {/* With large text the dots go under the name, or it would have a word to a line. */}
          <span className="min-w-0 flex-1 basis-36">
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
                      ticked ? 'bg-accent text-white' : 'border border-line group-enabled:group-hover:border-accent',
                      day === today && !ticked && 'border-accent/60',
                    )}
                  >
                    {ticked && <Check size={12} strokeWidth={3} />}
                  </span>
                </button>
              )
            })}
          </div>
          <Grid habit={h} today={today} />
          <p className="mt-3 text-xs text-muted">
            {thisWeek} of {h.per_week} this week.{' '}
            {h.total
              ? `${several ? 'All done on' : 'Done'} ${several ? plural(h.total, 'day') : h.total === 1 ? 'once' : `${h.total} times`} since ${format(parseISO(h.started), 'd MMMM')}.`
              : `Added ${format(parseISO(h.started), 'd MMMM')}.`}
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

/** The last twelve weeks, a column a week, so a habit taking shape is visible at a glance. A day with only some of its times done is paler. */
function Grid({ habit: h, today }: { habit: Habit; today: string }) {
  const done = new Set(h.days)
  const start = addDays(monday(parseISO(today)), -7 * (WEEKS - 1))
  return (
    <div className="grid grid-flow-col grid-rows-7 gap-[3px]" style={{ gridTemplateColumns: `repeat(${WEEKS}, 0.875rem)` }}>
      {Array.from({ length: WEEKS * 7 }, (_, i) => {
        const d = addDays(start, i)
        const day = iso(d)
        return (
          <span
            key={day}
            title={format(d, 'd MMM')}
            className={clsx(
              'size-3.5 rounded-[3px]',
              done.has(day) ? 'bg-accent' : h.parts?.[day] ? 'bg-accent/40' : day > today || day < h.started ? 'bg-raised/40' : 'bg-raised',
              day === today && 'ring-1 ring-accent/60',
            )}
          />
        )
      })}
    </div>
  )
}
