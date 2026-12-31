import { useQueries, useQueryClient, type UseQueryResult } from '@tanstack/react-query'
import clsx from 'clsx'
import { addDays, differenceInMinutes, format, isToday, isTomorrow, parseISO } from 'date-fns'
import { ChevronDown, Moon, Plus, Sun } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api as core } from '@/api'
import Loading from '@/components/Loading'
import { PlaceholderRows } from '@/components/Placeholder'
import { useLostTouch } from '@/lib/reach'
import { agenda, type DayBlock, type EventMoment, farOff, fold, lastDay, type OpenBlock, openDays, overlapping, place } from './agenda'
import { api, type Days } from './api'
import { dayName, iso, quarter } from './dates'
import { Tickable } from './Day'
import EventLink from './EventLink'
import { knownDays } from './offline'
import TripLink from './TripLink'
import { duration, type Moment } from './shape'
import { row } from '@/lib/rows'

/** How many days are asked for at first, then each time the end of the list comes near, up to about a year. */
const FIRST = 28
const THEN = 84
const PAGES = 5

type Add = (day: string, at?: string | null) => void

/**
 * Everything to come on one line through time: today from now on, then each day that has something on it. Runs of
 * open days close up into one row, and further days load as they are scrolled to, so the list is as long as the
 * calendar is full.
 */
export default function Upcoming({
  now,
  onAdd,
  onTick,
  onOpenDay,
}: {
  now: Date
  /** Opens a new event on a day; missing without Google Calendar. */
  onAdd?: Add
  onTick: () => void
  onOpenDay: (day: string) => void
}) {
  const lostTouch = useLostTouch() !== 'ok'
  const qc = useQueryClient()
  const today = iso(now)
  const [pages, setPages] = useState(1)
  const end = useRef<HTMLDivElement>(null)

  const loaded = useQueries({
    queries: Array.from({ length: pages }, (_, n) => {
      const start = iso(addDays(parseISO(today), n && FIRST + (n - 1) * THEN))
      const count = n ? THEN : FIRST
      return {
        queryKey: ['calendar', 'days', start, count],
        queryFn: () => api.days(start, count),
        staleTime: 60_000,
        placeholderData: () => knownDays(qc, start, count),
      }
    }),
  }) as UseQueryResult<Days>[]

  // Days only follow on from one another: a page still on its way holds back the ones after it.
  const gap = loaded.findIndex((q) => !q.data)
  const ready = gap === -1 ? loaded : loaded.slice(0, gap)
  const blocks = agenda(
    ready.flatMap((q) => q.data!.days),
    now,
  )
  const more = gap === -1 && pages < PAGES

  useEffect(() => {
    if (!more || !end.current) return
    const seen = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && setPages((p) => p + 1), {
      rootMargin: '800px',
    })
    seen.observe(end.current)
    return () => seen.disconnect()
  }, [more, pages])

  if (!ready.length) return <Loading query={loaded[0]} what="your calendar" rows={5} className="mt-4" />

  const last = loaded[loaded.length - 1]
  // Without the calendar, only tasks and reminders can be said to be missing.
  const events = ready.every((q) => q.data!.connected && (!q.data!.error || q.data!.kept))
  return (
    <div className="mt-2">
      {blocks.map((b) =>
        b.kind === 'open' ? (
          <OpenDays key={b.from} block={b} now={now} onAdd={onAdd} />
        ) : (
          <DaySection
            key={b.day.day}
            block={b}
            now={now}
            events={events}
            onAdd={onAdd}
            onTick={onTick}
            onOpen={() => onOpenDay(b.day.day)}
          />
        ),
      )}
      <div ref={end} />
      {gap !== -1 && last.isFetching && <PlaceholderRows rows={2} className="ml-[4.75rem]" />}
      {gap !== -1 && last.fetchStatus === 'paused' && lostTouch && (
        <p className="mt-4 ml-[4.75rem] text-sm text-muted">Later days show once you’re back online.</p>
      )}
      {gap !== -1 && last.isError && !last.isFetching && (
        <p className="mt-4 ml-[4.75rem] text-sm text-muted">
          Couldn’t load later days.{' '}
          <button onClick={() => void last.refetch()} className="press font-medium text-accent">
            Try again
          </button>
        </p>
      )}
      {gap === -1 && !more && (
        <p className="mt-6 ml-[4.75rem] text-sm text-muted">
          Nothing {blocks.length > 1 ? 'more ' : ''}
          {events ? 'planned' : 'to do'} in the next year.
        </p>
      )}
    </div>
  )
}

/** The column times sit in, and the line that runs down beside them. */
function Row({
  time,
  line,
  children,
  ...rest
}: {
  time?: React.ReactNode
  line?: React.ReactNode
} & React.ComponentProps<'li'>) {
  return (
    <li {...rest} className={clsx('flex gap-3', rest.className)}>
      <span className="w-11 shrink-0 text-right text-sm text-muted tabular-nums">{time}</span>
      <span aria-hidden className="flex w-1 shrink-0 justify-center">
        {line}
      </span>
      <div className="min-w-0 flex-1 pl-1">{children}</div>
    </li>
  )
}

const dashed = <span className="h-full border-l border-dashed border-line" />

function DaySection({
  block: b,
  now,
  events,
  onAdd,
  onTick,
  onOpen,
}: {
  block: DayBlock
  now: Date
  /** Whether the calendar could be read, so that no events means nothing is on. */
  events: boolean
  onAdd?: Add
  onTick: () => void
  onOpen: () => void
}) {
  const [earlier, setEarlier] = useState(false)
  const [all, setAll] = useState(false)
  const { day: d } = b
  const date = parseISO(d.day)
  const onToday = isToday(date)
  const { shown, more, until } = fold(b.flow, d.day, now)
  const flow = all ? b.flow : shown
  const overlaps = overlapping(b.flow)
  const next = onToday ? nextUp(b.flow) : undefined
  const todo = d.tasks.length + d.reminders.length
  const empty = !events
    ? 'Nothing to do today'
    : b.earlier.length
      ? 'No more events today'
      : b.allDay.length
        ? 'Nothing at a set time today'
        : todo
          ? 'No events today'
          : 'Nothing planned today'
  const aside = b.during.length ? b.during.join(', ') : farOff(d.day, now)

  return (
    // The arrows stop a row below the day's name, which stays at the top.
    <section aria-label={format(date, 'EEEE d MMMM')} className="animate-enter pb-5 [&_[data-row]]:scroll-mt-12">
      <div className="sticky top-0 z-10 -mx-1 flex items-baseline gap-2 bg-bg px-1 pt-2 pb-1">
        <h2 className="shrink-0">
          <button onClick={onOpen} title="Open this day" className="press flex items-baseline gap-2 text-left">
            <span className={clsx('section-title', onToday && 'text-accent')}>{dayName(d.day)}</span>
            <span className="text-sm text-muted">{format(date, onToday || isTomorrow(date) ? 'EEE d MMM' : 'd MMMM')}</span>
          </button>
        </h2>
        {aside && <span className="ml-auto truncate text-xs text-muted">{aside}</span>}
      </div>

      {/* Room for the line around the first row, which the day's name would cover. */}
      <ul className="pt-1.5">
        {b.trips.map((t) => (
          <Row key={t.id} line={dashed}>
            <TripLink trip={t} day={d.day} />
          </Row>
        ))}

        {b.earlier.length > 0 && (
          <Row line={dashed}>
            <Quiet onClick={() => setEarlier(!earlier)} open={earlier}>
              {b.earlier.length} earlier today
            </Quiet>
          </Row>
        )}
        {earlier && b.earlier.map((m) => <EventRow key={m.event.id} moment={m} />)}

        {d.clear.length > 0 && (
          <Row line={dashed} className="items-stretch">
            <p className="flex items-center gap-2 py-1.5 text-sm text-muted">
              {d.clear.includes('day') ? <Sun size={14} className="text-accent" /> : <Moon size={14} className="text-accent" />}
              {d.clear.includes('day') ? 'Kept clear' : 'Evening kept clear'}
            </p>
          </Row>
        )}

        {b.allDay.map((e) => (
          <Row key={e.id} time={<span className="block py-2 text-xs leading-5">All day</span>} line={dashed}>
            <EventLink
              event={e}
              className="my-0.5 -ml-1 flex items-baseline gap-2 rounded-xl bg-accent-soft px-3 py-1.5 hover:brightness-105"
            >
              <span className="truncate text-sm font-medium">{e.title}</span>
              {lastDay(e) > d.day && <span className="shrink-0 text-xs text-muted">until {format(parseISO(lastDay(e)), 'EEE d MMM')}</span>}
            </EventLink>
          </Row>
        ))}

        {onToday && !b.flow.length && (events || !todo) && (
          <Row line={dashed}>
            <Free onAdd={onAdd && (() => onAdd(d.day))}>{empty}</Free>
          </Row>
        )}

        {flow.map((m) =>
          m.kind === 'event' ? (
            <EventRow key={m.event.id} moment={m} now={now} next={m === next} overlaps={overlaps.has(m.event.id)} day={d.day} />
          ) : m.kind === 'now' ? (
            <li key="now" aria-label="Now" className="flex items-center gap-3 py-1">
              <span className="w-11 shrink-0 text-right text-2xs font-semibold tracking-wide text-accent uppercase">Now</span>
              <span className="flex w-1 shrink-0 justify-center">
                <span className="size-[7px] shrink-0 rounded-full bg-accent" />
              </span>
              <span className="h-px flex-1 bg-accent/30" />
            </li>
          ) : (
            <Row key={m.from.getTime()} line={dashed} style={{ minHeight: Math.min(56, 24 + m.minutes / 12) }} className="items-stretch">
              <Free onAdd={onAdd && (() => onAdd(d.day, quarter(m.from)))}>{m.label}</Free>
            </Row>
          ),
        )}

        {more > 0 && (
          <Row line={dashed}>
            <Quiet onClick={() => setAll(!all)} open={all}>
              {all ? 'Show fewer' : `${more} more, until ${until}`}
            </Quiet>
          </Row>
        )}
      </ul>

      {todo > 0 && (
        <ul className="mt-1">
          {d.tasks.map((t) => (
            <Tickable
              key={t.id}
              snug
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
              snug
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
    </section>
  )
}

/** What is on now, or else what comes next: the one thing in the list that stands out. */
function nextUp(flow: Moment[]) {
  const events = flow.filter((m): m is EventMoment => m.kind === 'event')
  return events.find((m) => m.current) ?? events[0]
}

function EventRow({
  moment: m,
  now,
  next,
  overlaps,
  day,
}: {
  moment: EventMoment
  now?: Date
  next?: boolean
  overlaps?: boolean
  day?: string
}) {
  const e = m.event
  const start = parseISO(e.start)
  const end = parseISO(e.end)
  const minutes = differenceInMinutes(end, start)
  const until = `until ${format(end, day && lastDay(e) > day ? 'EEE HH:mm' : 'HH:mm')}`
  const wait = now ? Math.ceil((start.getTime() - now.getTime()) / 60_000) : 0
  const when = m.current ? `Now, ${until}` : next ? `In ${duration(wait)}, ${until}` : until[0].toUpperCase() + until.slice(1)
  const details = [when, overlaps && 'overlaps', place(e)].filter(Boolean).join(' · ')

  return (
    <Row
      time={<span className={clsx('block', next ? 'pt-3' : 'pt-1.5', next && 'font-medium text-accent')}>{format(start, 'HH:mm')}</span>}
      line={<span className={clsx('my-1 w-1 rounded-full', next ? 'bg-accent' : 'bg-accent/40')} />}
      className={clsx(m.past && 'opacity-50')}
      // A longer event takes a little more room, so a day keeps its shape without an hour grid.
      style={{ minHeight: Math.min(104, 46 + minutes / 8) }}
    >
      <EventLink
        event={e}
        className={clsx(
          next
            ? 'my-1 -ml-1 rounded-2xl bg-panel px-3 py-2 shadow-card hover:shadow-lift'
            : '-ml-2 rounded-xl px-2 py-1 hover:bg-raised/70',
        )}
      >
        <span className="line-clamp-2 text-[0.9375rem] font-medium break-words">{e.title}</span>
        <span className="block truncate text-xs text-muted tabular-nums">{details}</span>
      </EventLink>
    </Row>
  )
}

/** Open time, which starts a new event when tapped. */
function Free({ onAdd, children }: { onAdd?: () => void; children: React.ReactNode }) {
  if (!onAdd) return <p className="flex h-full items-center py-1 text-sm text-muted">{children}</p>
  return (
    <button {...row()} onClick={onAdd} className="group press flex h-full w-full items-center gap-2 py-1 text-left text-sm text-muted hover:text-ink">
      <span className="truncate">{children}</span>
      <span className="flex shrink-0 items-center gap-0.5 text-xs font-medium text-accent transition on-hover touch:opacity-70">
        <Plus size={12} /> Add
      </span>
    </button>
  )
}

/** A quiet line that opens what is folded behind it. */
function Quiet({ onClick, open, children }: { onClick: () => void; open: boolean; children: React.ReactNode }) {
  return (
    <button
      {...row()}
      onClick={onClick}
      aria-expanded={open}
      className="press flex items-center gap-1 py-1.5 text-sm text-muted transition hover:text-ink"
    >
      {children}
      <ChevronDown size={14} className={clsx('transition-transform duration-300 ease-spring', open && 'rotate-180')} />
    </button>
  )
}

function OpenDays({ block: b, now, onAdd }: { block: OpenBlock; now: Date; onAdd?: Add }) {
  return (
    <ul className="animate-enter pb-5">
      <Row line={dashed} className="items-stretch">
        <Free onAdd={onAdd && (() => onAdd(b.from))}>
          <span className="text-ink/80">{openDays(b, now)}</span>
          <span className="ml-2">{b.during.length ? b.during.join(', ') : 'Open'}</span>
        </Free>
      </Row>
    </ul>
  )
}
