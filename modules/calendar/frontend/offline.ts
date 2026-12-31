import type { QueryClient } from '@tanstack/react-query'
import { addDays, parseISO } from 'date-fns'
import { api as app, type CalendarEvent } from '@/api'
import { reach } from '@/lib/reach'
import { api, type Day, type Days, type Trip } from './api'
import { eventKey } from './changes'
import { DAYS_BEFORE, WEEKS, iso, monday } from './dates'

export const tripsKey = ['calendar', 'trips']
export const tripKey = (id: string) => ['calendar', 'trip', id]
const TRIPS_AHEAD = 30

/** The page of the month view that has today: always at least five weeks ahead. */
const sixWeeks = (now: Date) => ['calendar', 'days', iso(monday(now)), WEEKS * 7]

/** How far ahead events are kept with everything they say. */
const EVENTS_AHEAD = 31
/** A very full month still downloads quickly. */
const MOST_EVENTS = 200
/** What an event says is read again when it changes. What goes with it, such as emails and notes, changes without it, so
 * it's also read again after a day; and a booking from an email, which doesn't say when it changed, after an hour. */
const EVENT_KEPT_MS = 24 * 3600_000
const BOOKING_KEPT_MS = 3600_000

/** Days already on the device, from whichever views loaded them: the newest copy of each. Undefined unless every
 * day asked for is there. */
export function knownDays(qc: QueryClient, start: string, count: number): Days | undefined {
  const pages = qc
    .getQueryCache()
    .findAll({ queryKey: ['calendar', 'days'] })
    .filter((q) => q.state.data)
    .sort((a, b) => a.state.dataUpdatedAt - b.state.dataUpdatedAt)
    .map((q) => q.state.data as Days)
  const byDay = new Map<string, Day>(pages.flatMap((p) => p.days.map((d) => [d.day, d] as const)))
  const days = Array.from({ length: count }, (_, i) => byDay.get(iso(addDays(parseISO(start), i))))
  const { connected, error, kept } = pages[pages.length - 1] ?? { connected: false }
  return days.every((d) => d !== undefined) ? { connected, error, kept, days } : undefined
}

/** The days the calendar opens on, and the six weeks of the month view, which the later days and weeks can be shown
 * from too. */
export const download = (qc: QueryClient) => inTurn(() => fetchAhead(qc))

async function fetchAhead(qc: QueryClient) {
  const now = new Date()
  const get = (start: string, count: number) =>
    qc.prefetchQuery({
      queryKey: ['calendar', 'days', start, count],
      queryFn: () => api.days(start, count),
      staleTime: 5 * 60_000,
    })
  await get(iso(addDays(now, -DAYS_BEFORE)), 7)
  await get(iso(monday(now)), WEEKS * 7)
  await qc.prefetchQuery({ queryKey: ['calendar', 'today'], queryFn: app.calendarToday, staleTime: 5 * 60_000 })
  await eventsAhead(qc, now)
  // Trips under way or close, whole: an airport is where the booking reference is wanted and the signal goes.
  await qc.prefetchQuery({ queryKey: tripsKey, queryFn: api.trips, staleTime: 5 * 60_000 })
  const trips = qc.getQueryData<Trip[]>(tripsKey) ?? []
  const [from, to] = [iso(now), iso(addDays(now, TRIPS_AHEAD))]
  for (const { id } of trips.filter((t) => t.last >= from && t.first <= to))
    await qc.prefetchQuery({ queryKey: tripKey(id), queryFn: () => api.trip(id), staleTime: 3600_000 })
}

/** Keeps everything the coming month's events say in step with the days: read ahead, read again once they've changed, and
 * let go when they're deleted. An event then opens whole, also where there's no signal. */
async function eventsAhead(qc: QueryClient, now: Date) {
  const [from, to] = [iso(now), iso(addDays(now, EVENTS_AHEAD))]
  // From the six weeks just read, rather than from whichever pages have these days: one may be older.
  const month = qc.getQueryData<Days>(sixWeeks(now))
  // Without Google's answer, an event missing from the days hasn't been deleted.
  if (!month?.connected || month.error) return
  const events = new Map(month.days.filter((d) => d.day >= from && d.day < to).flatMap((d) => d.events).map((e) => [JSON.stringify(eventKey(e)), e]))
  qc.removeQueries({
    queryKey: ['calendar', 'event'],
    type: 'inactive',
    predicate: (q) => {
      const kept = q.state.data as CalendarEvent | undefined
      const day = kept?.start.slice(0, 10)
      return !!day && day >= from && day < to && !events.has(JSON.stringify(q.queryKey))
    },
  })
  for (const e of [...events.values()].slice(0, MOST_EVENTS)) {
    const { data, dataUpdatedAt = 0 } = qc.getQueryState<CalendarEvent>(eventKey(e)) ?? {}
    const same = !!data && (data.updated ?? null) === (e.updated ?? null)
    if (same && Date.now() - dataUpdatedAt < (e.updated ? EVENT_KEPT_MS : BOOKING_KEPT_MS)) continue
    await qc.prefetchQuery({ queryKey: eventKey(e), queryFn: () => api.event(e), staleTime: 0, retry: false })
    if (reach() !== 'ok') return
  }
}

let turn: Promise<unknown> = Promise.resolve()
/** One at a time, so that two don't fetch the same. */
const inTurn = (run: () => Promise<unknown>) => (turn = turn.then(run, run))

/** The kept days that show Google's events, made from another version of the calendar than this. */
const outdated = (qc: QueryClient, version: string) =>
  qc.getQueryCache().findAll({
    queryKey: ['calendar'],
    predicate: (q) =>
      (q.queryKey[1] === 'days' || q.queryKey[1] === 'today') && !!q.state.data && (q.state.data as Days).version !== version,
  })

/** The version last caught up with, since the app opened. */
let caughtUp: string | undefined

/** Brings what's kept of the calendar up to date with the server's `version` of it: the days on show at once, then the
 * month ahead. It goes by what each page was made from, not by what was heard last, so a page that a change overtook on
 * its way here is found too. */
export async function catchUp(qc: QueryClient, version: string) {
  const moved = caughtUp !== undefined && caughtUp !== version
  caughtUp = version
  const old = outdated(qc, version).filter((q) => !q.state.isInvalidated)
  if (!old.length && !moved) return
  await Promise.all([
    qc.invalidateQueries({ predicate: (q) => old.includes(q) }),
    // An event or a trip that's open now, and what Home and Meetings say of the calendar.
    qc.invalidateQueries({ queryKey: ['calendar', 'event'], refetchType: 'active' }),
    qc.invalidateQueries({ queryKey: ['calendar', 'trip'] }),
    qc.invalidateQueries({ queryKey: tripsKey }),
    qc.invalidateQueries({ queryKey: ['meetings'] }),
    qc.invalidateQueries({ queryKey: ['brief'] }),
  ])
  await download(qc)
  // Weeks still as they were would show for a moment when opened. Without them, their days come from the month just read.
  const month = qc.getQueryData<Days>(sixWeeks(new Date()))
  if (month?.version !== version) return
  const left = outdated(qc, version).filter((q) => q.queryKey[1] === 'days')
  qc.removeQueries({ type: 'inactive', predicate: (q) => left.includes(q) })
}

/** Home's events for a new day, from the days downloaded before it. */
export function restored(qc: QueryClient, today: string) {
  const key = ['calendar', 'today']
  if (qc.getQueryData(key)) return
  const known = knownDays(qc, today, 1)
  if (known) {
    qc.setQueryData<{ connected: boolean; events: CalendarEvent[] }>(
      key,
      { connected: known.connected, events: known.days[0].events },
      { updatedAt: 0 },
    )
  }
}
