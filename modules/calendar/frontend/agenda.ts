import { addDays, differenceInCalendarDays, format, parseISO } from 'date-fns'
import type { CalendarEvent } from '@/api'
import type { Day, Trip } from './api'
import { iso } from './dates'
import { type Moment, moments } from './shape'

/** The shortest gap between two events that is worth naming in a list. */
const WORTH_NAMING = 60
/** A day further off with more events than this shows the first few, and the rest when asked. */
const FULL_DAY = 6
const FIRST_FEW = 4

export type EventMoment = Extract<Moment, { kind: 'event' }>

export interface DayBlock {
  kind: 'day'
  day: Day
  /** Today's events that are over. */
  earlier: EventMoment[]
  allDay: CalendarEvent[]
  /** Trips that start on it, or are under way today. */
  trips: Trip[]
  /** Timed events in order, with the longer gaps between them, and now on today. */
  flow: Moment[]
  /** Titles of events begun on an earlier day that are still going on. */
  during: string[]
}

/** Days in a row with nothing new on them. */
export interface OpenBlock {
  kind: 'open'
  from: string
  to: string
  days: number
  during: string[]
}

export type Block = DayBlock | OpenBlock

const firstDay = (e: CalendarEvent) => (e.all_day ? e.start.slice(0, 10) : iso(parseISO(e.start)))

/** The last day an event is on. An all-day event ends on the day after its last. */
export const lastDay = (e: CalendarEvent) =>
  e.all_day ? iso(addDays(parseISO(e.end.slice(0, 10)), -1)) : iso(new Date(parseISO(e.end).getTime() - 1))

/**
 * What's coming as one list, from the first of `days` (today): each day with something on it, and each run of open
 * days as a single block, so a busy week and an empty month both take the room they need. An event over several days
 * is listed on the first of them only. Open days at the very end are left off, as more may follow them.
 */
export function agenda(days: Day[], now: Date): Block[] {
  const out: Block[] = []
  let open: OpenBlock | null = null
  days.forEach((d, n) => {
    const isNew = (e: CalendarEvent) => n === 0 || firstDay(e) === d.day
    const trips = (d.trips ?? []).filter((t) => n === 0 || t.first === d.day)
    const during = [
      ...new Set([
        ...(d.trips ?? []).filter((t) => !trips.includes(t)).map((t) => t.title),
        ...d.events.filter((e) => !isNew(e)).map((e) => e.title),
      ]),
    ]
    if (n > 0 && !trips.length && !d.events.some(isNew) && !d.tasks.length && !d.reminders.length && !d.clear.length) {
      // A trip ending part way through splits the run, so its name covers only its own days.
      if (open?.during.join() === during.join()) Object.assign(open, { to: d.day, days: open.days + 1 })
      else {
        if (open) out.push(open)
        open = { kind: 'open', from: d.day, to: d.day, days: 1, during }
      }
      return
    }
    if (open) out.push(open)
    open = null
    out.push({
      kind: 'day',
      day: d,
      during,
      trips,
      allDay: d.events.filter((e) => e.all_day && isNew(e)),
      ...timed(d, now, isNew),
    })
  })
  return out
}

function timed(d: Day, now: Date, isNew: (e: CalendarEvent) => boolean): Pick<DayBlock, 'earlier' | 'flow'> {
  const all = moments(d, now).filter((m) => m.kind !== 'event' || isNew(m.event))
  const earlier = all.filter((m): m is EventMoment => m.kind === 'event' && m.past)
  const rest = all.filter((m) => m.kind !== 'event' || !m.past)
  if (!rest.some((m) => m.kind === 'event')) return { earlier, flow: [] }
  const isToday = d.day === iso(now)
  const flow = rest
    .map((m, n) => (m.kind === 'free' && rest[n - 1]?.kind === 'now' ? { ...m, label: `Free until ${format(m.to, 'HH:mm')}` } : m))
    .filter((m, n) => {
      if (m.kind !== 'free') return true
      // Only today says when it frees up; on other days the free time that matters is between things.
      const between = rest.slice(0, n).some((x) => x.kind === 'event') && rest.slice(n + 1).some((x) => x.kind === 'event')
      return m.minutes >= WORTH_NAMING && (between || isToday)
    })
  return { earlier, flow }
}

/** A long day's first few events, and how many are left after them. All of them for today and tomorrow. */
export function fold(flow: Moment[], day: string, now: Date): { shown: Moment[]; more: number; until: string } {
  const events = flow.filter((m) => m.kind === 'event')
  if (events.length <= FULL_DAY || differenceInCalendarDays(parseISO(day), now) <= 1) return { shown: flow, more: 0, until: '' }
  const last = flow.indexOf(events[FIRST_FEW - 1])
  const until = events.reduce((a, m) => (Date.parse(m.event.end) > Date.parse(a) ? m.event.end : a), events[0].event.end)
  return {
    shown: flow.slice(0, last + 1),
    more: events.length - FIRST_FEW,
    until: format(parseISO(until), 'HH:mm'),
  }
}

/** Ids of events that begin before an earlier one has ended. */
export function overlapping(flow: Moment[]): Set<string> {
  const out = new Set<string>()
  let ends = 0
  for (const m of flow) {
    if (m.kind !== 'event') continue
    if (Date.parse(m.event.start) < ends) out.add(m.event.id)
    ends = Math.max(ends, Date.parse(m.event.end))
  }
  return out
}

/** "Thursday", "Friday to Sunday" within the coming week, then dates: "9 to 21 January". */
export function openDays(b: OpenBlock, now: Date): string {
  const from = parseISO(b.from)
  const to = parseISO(b.to)
  const near = differenceInCalendarDays(to, now) < 7
  const name = (d: Date) => (differenceInCalendarDays(d, now) === 1 ? 'Tomorrow' : format(d, 'EEEE'))
  if (b.days === 1) return near ? name(from) : format(from, 'EEEE d MMMM')
  const joined = b.days === 2 ? 'and' : 'to'
  if (near) return `${name(from)} ${joined} ${format(to, 'EEEE')}`
  return `${format(from, b.from.slice(0, 7) === b.to.slice(0, 7) ? 'd' : 'd MMMM')} ${joined} ${format(to, 'd MMMM')}`
}

/** How far off a day is, once its name alone doesn't say: "in 3 weeks". */
export function farOff(day: string, now: Date): string {
  const days = differenceInCalendarDays(parseISO(day), now)
  if (days < 14) return ''
  return days < 60 ? `in ${Math.floor(days / 7)} weeks` : `in ${Math.floor(days / 30.4)} months`
}

/** Where an event is, in few words: a link to a call reads as a video call. */
export function place(e: CalendarEvent): string {
  const at = e.location?.trim() ?? ''
  if (/^https?:\/\//.test(at) || (!at && e.call_url)) return 'Video call'
  return at.split('\n')[0]
}
