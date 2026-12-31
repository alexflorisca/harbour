import { useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { format, isToday, isTomorrow, parseISO } from 'date-fns'
import { Bell, MapPin, Moon, Plus, Sun } from 'lucide-react'
import { useState } from 'react'
import { api as core, type CalendarEvent, type Mention } from '@/api'
import { TaskLinks } from '@/components/TaskText'
import { type Day, type Part } from './api'
import { type Moment, moments } from './shape'
import { dayName, iso, quarter } from './dates'
import EventLink from './EventLink'
import { Timeline } from './Timeline'
import type { Span } from './useDragEvent'
import { showError } from '@/lib/showError'
import { openInside } from '@/lib/openLink'
import { sayTicked } from '@/lib/ticked'
import { leaveRow, row } from '@/lib/rows'

/** A day as a list of its moments (events, free stretches, tasks), or as a timeline against its hours. */
export function DayView({
  day: d,
  now,
  timeline,
  onAdd,
  onTick,
  onKeepClear,
  onMove,
}: {
  day: Day
  now: Date
  /** Lay the day out against its hours, under a header that already names it. */
  timeline?: boolean
  /** Opens a new event on this day, at a time or all day; missing without Google Calendar. */
  onAdd?: (day: string, at?: string | null) => void
  onTick: () => void
  onKeepClear: (part: Part, clear: boolean) => void
  /** With a timeline: an event was dragged to a new time. */
  onMove?: (event: CalendarEvent, to: Span) => void
}) {
  const date = parseISO(d.day)
  const allDay = d.events.filter((e) => e.all_day)
  const flow = moments(d, now)
  const clearDay = d.clear.includes('day')
  const clearEvening = d.clear.includes('evening')
  const past = d.day < iso(now)

  return (
    <section className={clsx('animate-enter', !timeline && 'mt-6')}>
      {!timeline && (
        <div className="flex items-baseline gap-2">
          <h2 className="section-title">{dayName(d.day)}</h2>
          <span className="text-sm text-muted">{format(date, isToday(date) || isTomorrow(date) ? 'EEEE d MMMM' : 'd MMMM')}</span>
          {onAdd && (
            <button
              onClick={() => onAdd(d.day)}
              className="press ml-auto flex shrink-0 items-center gap-1 self-center rounded-full px-2.5 py-1 text-xs font-medium text-accent hover:bg-accent-soft"
            >
              <Plus size={13} /> Add
            </button>
          )}
        </div>
      )}

      {clearDay && (
        <p className="mt-3 flex items-center gap-2 rounded-xl bg-accent-soft px-3 py-2 text-sm text-ink">
          <Sun size={15} className="text-accent" /> Kept clear
        </p>
      )}

      {(allDay.length > 0 || d.tasks.length > 0 || d.reminders.length > 0) && (
        <ul className="mt-3 space-y-1">
          {allDay.map((e) => (
            <li key={e.id}>
              <EventLink event={e} className="flex items-center gap-3 rounded-xl px-3 py-2 hover:bg-raised">
                <span className="w-12 shrink-0 text-xs text-muted">All day</span>
                <span className="min-w-0 truncate text-sm font-medium">{e.title}</span>
              </EventLink>
            </li>
          ))}
          {d.tasks.map((t) => (
            <Tickable
              key={t.id}
              text={t.text}
              mentions={t.mentions}
              time={t.time}
              to={`/tasks?task=${t.id}`}
              save={() => core.tickTask(t.id, d.day)}
              undo={() => core.untickTask(t.id, d.day)}
              onDone={onTick}
            />
          ))}
          {d.reminders.map((r) => (
            <Tickable
              key={r.id}
              text={r.text}
              reminder
              to={`/?item=${r.item_id}`}
              save={() => core.updateReminder(r.id, { done: true })}
              undo={() => core.updateReminder(r.id, { done: false })}
              onDone={onTick}
            />
          ))}
        </ul>
      )}

      {timeline ? (
        <>
          <Timeline day={d} flow={flow} now={now} past={past} onAdd={onAdd && ((at) => onAdd(d.day, at))} onMove={onMove ?? (() => {})} />
          {onAdd && (
            <p className="mt-2 text-xs text-faint">
              Tap an open time to add an event there.
              {d.events.some((e) => e.editable && !e.all_day) && (
                <>
                  {' '}
                  <span className="touch:hidden">Drag</span>
                  <span className="hidden touch:inline">Hold and drag</span> an event to move it, or its bottom edge to change its length.
                </>
              )}
            </p>
          )}
        </>
      ) : (
        <ol className="mt-3">
          {flow.map((m, n) => (
            <MomentRow
              key={m.kind === 'event' ? m.event.id : `${m.kind}${n}`}
              moment={m}
              dim={past}
              onAdd={onAdd && ((at) => onAdd(d.day, at))}
            />
          ))}
        </ol>
      )}

      {!past && (
        <div className="mt-6 flex flex-wrap gap-2">
          <ClearToggle on={clearDay} onClick={() => onKeepClear('day', !clearDay)} icon={<Sun size={14} />}>
            {clearDay ? 'Day kept clear' : 'Keep the day clear'}
          </ClearToggle>
          {!clearDay && (
            <ClearToggle on={clearEvening} onClick={() => onKeepClear('evening', !clearEvening)} icon={<Moon size={14} />}>
              {clearEvening ? 'Evening kept clear' : 'Keep the evening clear'}
            </ClearToggle>
          )}
        </div>
      )}
      {!past && <p className="mt-3 text-xs text-faint">Kept-clear time stays in Harbour and isn’t sent to Google.</p>}
    </section>
  )
}

function MomentRow({ moment: m, dim, onAdd }: { moment: Moment; dim: boolean; onAdd?: (at: string) => void }) {
  if (m.kind === 'now')
    return (
      <li aria-label="Now" className="flex items-center gap-3 py-1">
        <span className="w-12 shrink-0 text-right text-2xs font-semibold tracking-wide text-accent uppercase">Now</span>
        <span className="h-px flex-1 bg-accent/60" />
      </li>
    )
  if (m.kind === 'free')
    return (
      <li className="flex gap-3" style={{ minHeight: `${Math.min(88, Math.max(28, m.minutes / 4))}px` }}>
        <span className="flex w-12 shrink-0 justify-end">
          <span className="mr-2 w-px border-l border-dashed border-line" />
        </span>
        {onAdd && m.minutes >= 30 ? (
          <button
            {...row()}
            onClick={() => onAdd(quarter(m.from))}
            className="group press flex items-center gap-2 self-center rounded-full py-1 pr-2.5 text-left text-sm text-muted transition hover:text-ink"
          >
            {m.label}
            <span className="flex items-center gap-0.5 text-xs font-medium text-accent transition on-hover">
              <Plus size={12} /> Add
            </span>
          </button>
        ) : (
          <span className="self-center text-sm text-muted">{m.label}</span>
        )}
      </li>
    )
  const e = m.event
  const start = parseISO(e.start)
  const end = parseISO(e.end)
  return (
    <li className={clsx('transition-opacity', (m.past || dim) && 'opacity-50')}>
      <EventLink event={e} className="flex gap-3 rounded-xl py-2 pr-3 hover:bg-raised">
        <span
          className={clsx(
            'w-12 shrink-0 pt-0.5 text-right tabular-nums',
            m.current ? 'text-2xs leading-5 font-semibold tracking-wide text-accent uppercase' : 'text-sm text-muted',
          )}
        >
          {m.current ? 'Now' : format(start, 'HH:mm')}
        </span>
        <span className="min-w-0 flex-1 border-l-2 border-accent pl-3">
          <span className="block truncate font-medium">{e.title}</span>
          <span className="flex items-center gap-1 truncate text-xs text-muted">
            {m.current ? `${format(start, 'HH:mm')} until ${format(end, 'HH:mm')}` : `Until ${format(end, 'HH:mm')}`}
            {e.location && (
              <>
                {' · '}
                <MapPin size={11} className="shrink-0" />
                <span className="truncate">{e.location}</span>
              </>
            )}
          </span>
        </span>
      </EventLink>
    </li>
  )
}

/** A task or reminder to tick off, which opens over the calendar. `snug` lines its ring up with the timeline of the Upcoming list. */
export function Tickable({
  text,
  mentions,
  time,
  reminder,
  to,
  snug,
  save,
  undo,
  onDone,
}: {
  text: string
  mentions?: Mention[]
  time?: string | null
  reminder?: boolean
  /** The task, or the note a reminder is from. */
  to: string
  snug?: boolean
  save: () => Promise<unknown>
  undo: () => Promise<unknown>
  onDone: () => void
}) {
  const qc = useQueryClient()
  const [done, setDone] = useState(false)
  const tick = async () => {
    setDone(true)
    try {
      const saving = save()
      sayTicked(qc, {
        text,
        saving,
        undo,
        onUndo: () => setDone(false),
      })
      await saving
      onDone()
    } catch (e) {
      setDone(false)
      showError(e)
    }
  }
  // Gone at the tap, so the next one doesn't move from under the finger a moment later.
  if (done) return null
  return (
    <li className={clsx('flex items-center rounded-xl', snug ? 'gap-2' : 'gap-3 px-3')}>
      <span className={clsx('flex shrink-0 justify-end', snug ? 'w-[4.25rem]' : 'w-12')}>
        <button
          aria-label={`Done: ${text}`}
          onClick={tick}
          className="press grid size-5 place-items-center rounded-full border-2 border-line transition hover:border-accent"
        />
      </span>
      <div className={clsx('under-links flex min-w-0 flex-1 items-center gap-3 hover:text-accent', snug ? 'py-1.5' : 'py-2')}>
        <button
          {...row({ x: () => (leaveRow(), void tick()) })}
          onClick={() => openInside(to, true)}
          aria-label={[text, time].filter(Boolean).join(', ')}
          className="absolute inset-0 rounded-lg"
        />
        <span className="min-w-0 flex-1 truncate text-sm">
          <TaskLinks task={{ text, mentions }} />
        </span>
        {time && <span className="shrink-0 text-xs text-muted tabular-nums">{time}</span>}
        {reminder && <Bell size={13} className="shrink-0 text-faint" />}
      </div>
    </li>
  )
}

function ClearToggle({
  on,
  onClick,
  icon,
  children,
}: {
  on: boolean
  onClick: () => void
  icon: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <button onClick={onClick} aria-pressed={on} className="pill">
      {icon}
      {children}
    </button>
  )
}
