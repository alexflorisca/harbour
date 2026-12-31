import { addDays, differenceInMinutes, format, max, min, parseISO, startOfDay, startOfMinute } from 'date-fns'
import type { CalendarEvent } from '@/api'
import type { Day } from './api'

/** Where an open morning starts and an evening begins, for naming free time. */
const DAY_STARTS = 8
export const EVENING_STARTS = 18
const DAY_ENDS = 22

export type Level = 0 | 1 | 2 | 3

const dayStart = (day: string) => startOfDay(parseISO(day))

/** Minutes of a timed event that fall on `day`. */
function minutesOn(e: CalendarEvent, day: string): number {
  if (e.all_day) return 0
  const from = dayStart(day)
  const to = addDays(from, 1)
  return Math.max(0, differenceInMinutes(min([parseISO(e.end), to]), max([parseISO(e.start), from])))
}

/** How full a day is, in rough minutes: time in events, plus a little for each all-day thing and each task. */
export function load(d: Day): number {
  return d.events.reduce((sum, e) => sum + (e.all_day ? 20 : minutesOn(e, d.day)), 0) + 15 * (d.tasks.length + d.reminders.length)
}

export function level(d: Day): Level {
  const m = load(d)
  return m === 0 ? 0 : m < 90 ? 1 : m < 240 ? 2 : 3
}

/** Seven hours of things or more is as high as the ground goes. */
const PEAK = 420

/**
 * The outline of a line of hills, 100 wide for each day and 100 high, from how full the days are. `lift` keeps even
 * open days that far off the ground.
 */
export function ridge(loads: number[], lift: number): string {
  const y = loads.map((m) => 100 - lift - (90 - lift) * Math.min(1, m / PEAK) ** 0.6)
  const x = (i: number) => 100 * i + 50
  // Level at each day's own height, so no curve rises above the fuller day or dips below the emptier one.
  const curves = y.slice(1).map((to, i) => `C${x(i) + 50} ${y[i].toFixed(1)} ${x(i) + 50} ${to.toFixed(1)} ${x(i + 1)} ${to.toFixed(1)}`)
  return `M0 100V${y[0].toFixed(1)}H50${curves.join('')}H${100 * loads.length}V100Z`
}

export const things = (d: Day) => d.events.length + d.tasks.length + d.reminders.length

const count = (n: number) => (n === 1 ? 'One thing' : `${n} things`)

/** One line on the shape of the coming week, from today: what today holds, then where the week is fullest. */
export function weekLine(days: Day[]): string {
  const [today, ...rest] = days
  if (!today) return ''
  const first = today.clear.includes('day')
    ? 'Today is kept clear.'
    : things(today)
      ? `${count(things(today))} today.`
      : 'Nothing planned today.'
  const week = rest.slice(0, 6)
  const open = week.filter((d) => level(d) === 0).length
  if (open === week.length) return `${first} The rest of the week is open.`
  const fullest = week.reduce((a, b) => (load(b) > load(a) ? b : a))
  const when = format(parseISO(fullest.day), 'EEEE')
  return `${first} Fullest on ${when}${open ? `, with ${open === 1 ? 'one open day' : `${open} open days`}` : ''}.`
}

export function duration(minutes: number): string {
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  if (!h) return `${m} min`
  return m ? `${h} h ${m} min` : `${h} h`
}

export type Moment =
  | { kind: 'event'; event: CalendarEvent; past: boolean; current: boolean }
  | { kind: 'free'; minutes: number; label: string; from: Date; to: Date }
  | { kind: 'now' }

const hhmm = (d: Date) => format(d, 'HH:mm')

/**
 * A day's timed events in order, with the free time between them named, so open time reads as something
 * there rather than an empty slot. On today, time already gone is not offered as free, and "now" sits in place.
 */
export function moments(d: Day, now = new Date()): Moment[] {
  const from = dayStart(d.day)
  const isToday = format(now, 'yyyy-MM-dd') === d.day
  const timed = d.events.filter((e) => !e.all_day).sort((a, b) => a.start.localeCompare(b.start))
  const out: Moment[] = []
  let cursor = new Date(from.getTime() + DAY_STARTS * 3600_000)
  if (isToday && now > cursor) cursor = startOfMinute(now)
  let nowPlaced = !isToday
  const end = new Date(from.getTime() + DAY_ENDS * 3600_000)

  const placeNow = (before: Date) => {
    if (!nowPlaced && now < before) {
      out.push({ kind: 'now' })
      nowPlaced = true
    }
  }

  for (const e of timed) {
    const start = max([parseISO(e.start), from])
    const finish = parseISO(e.end)
    placeNow(start)
    const gap = differenceInMinutes(start, cursor)
    if (gap >= 15)
      out.push({
        kind: 'free',
        minutes: gap,
        label: out.length ? `${duration(gap)} free` : `Free until ${hhmm(start)}`,
        from: cursor,
        to: start,
      })
    const current = isToday && start <= now && now < finish
    if (current) nowPlaced = true
    out.push({ kind: 'event', event: e, past: isToday && finish <= now, current })
    if (finish > cursor) cursor = finish
  }
  placeNow(end)
  const left = differenceInMinutes(end, cursor)
  if (left >= 30)
    out.push({
      kind: 'free',
      minutes: left,
      label: !timed.length ? (isToday ? 'Free for the rest of the day' : 'Free all day') : `Free from ${hhmm(cursor)}`,
      from: cursor,
      to: end,
    })
  if (!nowPlaced) out.push({ kind: 'now' })
  return out
}

interface Placed {
  event: CalendarEvent
  /** Minutes from the start of the day. */
  from: number
  to: number
  /** Side-by-side position among events that overlap it. */
  lane: number
  lanes: number
}

/** A day's timed events in minutes from midnight, with overlapping ones given lanes to sit side by side. */
export function place(d: Day): Placed[] {
  const start = dayStart(d.day)
  const placed: Placed[] = d.events
    .filter((e) => !e.all_day)
    .map((e) => ({
      event: e,
      from: Math.max(0, differenceInMinutes(parseISO(e.start), start)),
      to: Math.min(24 * 60, differenceInMinutes(parseISO(e.end), start)),
      lane: 0,
      lanes: 1,
    }))
    .filter((p) => p.to > p.from)
    .sort((a, b) => a.from - b.from || b.to - a.to)
  let cluster: Placed[] = []
  let ends: number[] = []
  const close = () => cluster.forEach((p) => (p.lanes = ends.length))
  for (const p of placed) {
    if (cluster.length && p.from >= Math.max(...ends)) {
      close()
      cluster = []
      ends = []
    }
    const lane = ends.findIndex((end) => end <= p.from)
    p.lane = lane === -1 ? ends.length : lane
    ends[p.lane] = p.to
    cluster.push(p)
  }
  close()
  return placed
}

/** The hours to show for some days: 07:00 to 22:00, stretched to fit any event outside them. */
export function hourRange(days: Day[]): [number, number] {
  const all = days.flatMap(place)
  const first = Math.min(7, ...all.map((p) => Math.floor(p.from / 60)))
  const last = Math.max(DAY_ENDS, ...all.map((p) => Math.ceil(p.to / 60)))
  return [first, last]
}

/** Up to three times the day is free from, rounded up to the quarter hour, for one-tap picking. */
export function freeStarts(day: Day, now = new Date()): string[] {
  const starts: string[] = []
  for (const m of moments(day, now)) {
    if (m.kind !== 'free' || m.minutes < 30) continue
    const from = m.from.getHours() * 60 + m.from.getMinutes()
    const rounded = Math.ceil(from / 15) * 15
    if (rounded + 30 > from + m.minutes) continue
    const t = `${String(Math.floor(rounded / 60) % 24).padStart(2, '0')}:${String(rounded % 60).padStart(2, '0')}`
    if (!starts.includes(t)) starts.push(t)
    if (starts.length === 3) break
  }
  return starts
}
