import clsx from 'clsx'
import { differenceInMinutes, format, parseISO, startOfDay } from 'date-fns'
import { Moon, Plus } from 'lucide-react'
import { useState } from 'react'
import type { CalendarEvent } from '@/api'
import { type Day } from './api'
import { EVENING_STARTS, hourRange, type Moment, place } from './shape'
import { hhmm, iso } from './dates'
import EventLink from './EventLink'
import { type Span, useDragEvent } from './useDragEvent'

const HOUR = 52
const GUTTER = '3.5rem'

/** The day against its hours: events placed by time, side by side where they overlap, free stretches named. */
export function Timeline({
  day: d,
  flow,
  now,
  past,
  onAdd,
  onMove,
}: {
  day: Day
  flow: Moment[]
  now: Date
  past: boolean
  onAdd?: (at: string) => void
  /** An event was dragged to a new time, in minutes from midnight. */
  onMove: (event: CalendarEvent, to: Span) => void
}) {
  const [ghost, setGhost] = useState<number | null>(null)
  const [first, last] = hourRange([d])
  const y = (minutes: number) => ((minutes - first * 60) / 60) * HOUR
  const ofDay = (t: Date) => differenceInMinutes(t, startOfDay(parseISO(d.day)))
  const isNow = d.day === iso(now)
  const nowAt = ofDay(now)
  const clearEvening = d.clear.includes('evening') && !d.clear.includes('day')

  // Empty time can be tapped to start an event there, snapped to the half hour above the pointer.
  const slotAt = (e: React.MouseEvent<HTMLDivElement>): number | null => {
    const box = e.currentTarget.getBoundingClientRect()
    if ((e.target as HTMLElement).closest('[data-event]') || e.clientX - box.left < 56) return null
    const m = first * 60 + Math.floor((((e.clientY - box.top) / HOUR) * 60) / 30) * 30
    return m >= first * 60 && m < last * 60 ? m : null
  }

  return (
    <div
      className={clsx('relative mt-3', onAdd && 'cursor-cell')}
      style={{ height: y(last * 60) + 8 }}
      onPointerMove={onAdd && ((e) => setGhost(e.pointerType === 'mouse' ? slotAt(e) : null))}
      onPointerLeave={() => setGhost(null)}
      onClick={
        onAdd &&
        ((e) => {
          const m = slotAt(e)
          if (m !== null) onAdd(hhmm(m))
        })
      }
    >
      {ghost !== null && (
        <div
          aria-hidden
          className="pointer-events-none absolute right-0 flex animate-fade items-start rounded-lg border border-dashed border-accent/50 px-2 py-1 text-xs font-medium text-accent"
          style={{ left: GUTTER, top: y(ghost) + 1, height: HOUR - 2 }}
        >
          <Plus size={12} className="mt-px mr-1" /> {hhmm(ghost)}
        </div>
      )}
      {Array.from({ length: last - first + 1 }, (_, n) => first + n).map((h) => (
        <div key={h} aria-hidden className="absolute right-0 left-0 flex items-center gap-2" style={{ top: y(h * 60) - 7 }}>
          <span className="w-12 shrink-0 text-right text-2xs text-faint tabular-nums">{String(h % 24).padStart(2, '0')}:00</span>
          <span className="h-px flex-1 bg-line/40" />
        </div>
      ))}

      {clearEvening && (
        <div
          className="absolute right-0 flex items-start justify-end rounded-xl bg-accent-soft/70 px-2 py-1"
          style={{
            left: GUTTER,
            top: y(EVENING_STARTS * 60),
            height: y(last * 60) - y(EVENING_STARTS * 60),
          }}
        >
          <span className="flex items-center gap-1 text-2xs text-muted">
            <Moon size={11} /> Evening kept clear
          </span>
        </div>
      )}

      {flow.map((m, n) =>
        m.kind === 'free' && m.minutes >= 45 ? (
          <div
            key={`free${n}`}
            className="absolute right-0 flex items-center pl-3 text-xs text-muted"
            style={{
              left: GUTTER,
              top: y(ofDay(m.from)),
              height: y(ofDay(m.to)) - y(ofDay(m.from)),
            }}
          >
            <span className="rounded bg-panel pr-1.5">{m.label}</span>
          </div>
        ) : null,
      )}

      {place(d).map((p) => (
        <Block
          key={p.event.id}
          event={p.event}
          at={p}
          top={y}
          gone={past || (isNow && p.to <= nowAt)}
          // One that starts or ends on another day is moved from its form.
          movable={!!p.event.editable && differenceInMinutes(parseISO(p.event.end), parseISO(p.event.start)) === p.to - p.from}
          onMove={(to) => onMove(p.event, to)}
          style={{
            left: `calc(${GUTTER} + (100% - ${GUTTER}) * ${p.lane / p.lanes})`,
            width: `calc((100% - ${GUTTER}) / ${p.lanes} - 4px)`,
          }}
        />
      ))}

      {isNow && nowAt >= first * 60 && nowAt <= last * 60 && (
        <div aria-label="Now" className="pointer-events-none absolute right-0 left-0 flex items-center gap-2" style={{ top: y(nowAt) - 7 }}>
          <span className="w-12 shrink-0 rounded bg-panel text-right text-2xs font-semibold tracking-wide text-accent uppercase">Now</span>
          <span className="relative h-px flex-1 bg-accent">
            <span className="absolute -top-[3px] -left-[3px] size-[7px] rounded-full bg-accent" />
          </span>
        </div>
      )}
    </div>
  )
}

/** An event at its hours. One that can be changed is dragged to another time, or longer by its bottom edge. */
function Block({
  event: e,
  at,
  top,
  gone,
  movable,
  onMove,
  style,
}: {
  event: CalendarEvent
  at: Span
  top: (minutes: number) => number
  gone: boolean
  movable: boolean
  onMove: (to: Span) => void
  style: React.CSSProperties
}) {
  const [el, setEl] = useState<HTMLElement | null>(null)
  const held = useDragEvent(el, at, HOUR, movable, onMove)
  const { from, to } = held ?? at
  const height = Math.max(22, top(to) - top(from) - 2)
  return (
    <EventLink
      ref={setEl}
      event={e}
      className={clsx(
        'absolute overflow-hidden rounded-lg border-l-2 border-accent bg-accent-soft px-2 py-1 text-xs select-none [-webkit-touch-callout:none]',
        held ? 'z-10 cursor-grabbing shadow-lift ring-1 ring-accent/40' : 'hover:brightness-105',
        gone && !held && 'opacity-50',
      )}
      style={{ ...style, top: top(from) + 1, height }}
    >
      <span className="block truncate font-medium text-ink">
        {/* A short one has room for one line, which while it's held says where it will land. */}
        {held && height < 38 ? `${hhmm(from)}–${hhmm(to)} ${e.title}` : e.title}
      </span>
      {height >= 38 && (
        <span className="block truncate text-muted tabular-nums">
          {hhmm(from)}–{hhmm(to)}
          {e.location && !held && ` · ${e.location}`}
        </span>
      )}
      {movable && height >= 36 && <span aria-hidden className="absolute inset-x-0 bottom-0 h-2 cursor-ns-resize" />}
    </EventLink>
  )
}

/** A week as seven ribbons, one a day, each showing where its time goes. */
export function WeekRibbons({
  days,
  now,
  onPick,
  onAdd,
}: {
  days: Day[]
  now: Date
  onPick: (day: string) => void
  onAdd?: (day: string) => void
}) {
  const [first, last] = hourRange(days)
  const span = (last - first) * 60
  const pct = (minutes: number) => `${(Math.min(Math.max(minutes - first * 60, 0), span) / span) * 100}%`
  const today = iso(now)
  const nowAt = differenceInMinutes(now, startOfDay(now))
  const ticks = Array.from({ length: last - first + 1 }, (_, n) => first + n).filter((h) => h % 4 === 0)

  return (
    <div>
      <div aria-hidden className="relative mb-1 ml-14 h-3">
        {ticks.map((h) => (
          <span key={h} className="absolute -translate-x-1/2 text-[0.625rem] text-faint tabular-nums" style={{ left: pct(h * 60) }}>
            {String(h % 24).padStart(2, '0')}
          </span>
        ))}
      </div>
      <ol className="space-y-0.5">
        {days.map((d, n) => {
          const placed = place(d)
          const allDay = d.events.filter((e) => e.all_day)
          const clearDay = d.clear.includes('day')
          const dayPast = d.day < today
          const summary = [
            ...allDay.map((e) => e.title),
            ...placed.map(({ event: e }) => {
              const [start, end] = [parseISO(e.start), parseISO(e.end)]
              if (iso(start) === d.day) return `${format(start, 'HH:mm')} ${e.title}`
              // Begun on an earlier day, it says when it ends.
              return iso(end) === d.day ? `${e.title} until ${format(end, 'HH:mm')}` : e.title
            }),
            ...(d.tasks.length + d.reminders.length ? [`${d.tasks.length + d.reminders.length} to do`] : []),
          ]
          return (
            <li key={d.day} style={{ animationDelay: `${n * 30}ms` }} className="group relative animate-fade">
              <button
                onClick={() => onPick(d.day)}
                className={clsx(
                  'press flex w-full items-start gap-2 rounded-xl py-2 text-left transition hover:bg-raised/60',
                  onAdd ? 'pr-10' : 'pr-1',
                  dayPast && 'opacity-55',
                )}
              >
                <span className="w-12 shrink-0 text-center leading-tight">
                  <span className="block text-2xs text-muted">{format(parseISO(d.day), 'EEE')}</span>
                  <span className={clsx('block text-base font-semibold tabular-nums', d.day === today && 'text-accent')}>
                    {format(parseISO(d.day), 'd')}
                  </span>
                </span>
                <span className="min-w-0 flex-1 pt-0.5">
                  <span
                    className={clsx(
                      'relative block h-6 overflow-hidden rounded-lg',
                      clearDay ? 'border border-dashed border-accent/60' : 'bg-raised/70',
                    )}
                  >
                    {d.clear.includes('evening') && !clearDay && (
                      <span className="absolute inset-y-0 right-0 bg-accent-soft" style={{ left: pct(EVENING_STARTS * 60) }} />
                    )}
                    {placed.map((p) => (
                      <span
                        key={p.event.id}
                        className={clsx('absolute inset-y-1 rounded-[3px] bg-accent/70', d.day === today && p.to <= nowAt && 'opacity-50')}
                        style={{
                          left: pct(p.from),
                          width: `max(3px, calc(${pct(p.to)} - ${pct(p.from)} - 1px))`,
                        }}
                      />
                    ))}
                    {d.day === today && nowAt > first * 60 && nowAt < last * 60 && (
                      <span className="absolute inset-y-0 w-0.5 bg-ink/80" style={{ left: pct(nowAt) }} />
                    )}
                  </span>
                  <span className="mt-1 block truncate text-xs text-muted">
                    {clearDay ? 'Kept clear' : summary.length ? summary.join(' · ') : <span className="text-faint">Open</span>}
                  </span>
                </span>
              </button>
              {onAdd && (
                <button
                  onClick={() => onAdd(d.day)}
                  aria-label={`New event on ${format(parseISO(d.day), 'EEEE d MMMM')}`}
                  className="tap press absolute top-2 right-1 grid size-7 place-items-center rounded-full text-accent transition hover:bg-accent-soft on-hover touch:opacity-60"
                >
                  <Plus size={15} />
                </button>
              )}
            </li>
          )
        })}
      </ol>
    </div>
  )
}
