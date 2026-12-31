import { differenceInCalendarDays, format, isSameYear, parseISO } from 'date-fns'
import type { HomeLine } from '@/module'
import { plural } from '@/lib/format'
import { saysYear } from '@/lib/year'
import type { Trip } from './api'
import { iso } from './dates'

export const tripPage = (t: Pick<Trip, 'id'>) => `/trips?trip=${t.id}`

const apart = (from: string, to: string) => differenceInCalendarDays(parseISO(to), parseISO(from))

/** "Fri 15 to Mon 18 January", with the year when that is far off. */
export function tripDays(t: Trip, now: Date): string {
  const [first, last] = [parseISO(t.first), parseISO(t.last)]
  const end = format(last, `EEE d MMMM${saysYear(last, now) ? ' yyyy' : ''}`)
  if (t.first === t.last) return end
  const start = t.first.slice(0, 7) === t.last.slice(0, 7) ? 'EEE d' : isSameYear(first, last) || !saysYear(last, now) ? 'EEE d MMMM' : 'EEE d MMMM yyyy'
  return `${format(first, start)} to ${end}`
}

export const nights = (t: Trip) => (t.first === t.last ? '1 day' : plural(apart(t.first, t.last), 'night'))

/** How far off a trip is, or how far into it today is: "In 3 weeks", "Day 2 of 4". Empty once it's over. */
export function tripWait(t: Trip, now: Date): string {
  const today = iso(now)
  if (today > t.last) return ''
  if (today >= t.first) return `Day ${apart(t.first, today) + 1} of ${apart(t.first, t.last) + 1}`
  const days = apart(today, t.first)
  if (days === 1) return 'Tomorrow'
  if (days < 14) return `In ${days} days`
  return days < 60 ? `In ${Math.floor(days / 7)} weeks` : `In ${Math.floor(days / 30.4)} months`
}

/** Where a trip is up to, from 0 before it to 1 once it's over. */
export function tripShare(t: Trip, now: Date): number {
  const from = parseISO(t.first).getTime()
  const to = parseISO(t.last).getTime() + 24 * 3600_000
  return Math.min(1, Math.max(0, (now.getTime() - from) / (to - from)))
}

/** For Home: "Lisbon starts tomorrow", "Lisbon until Monday". */
export function homeLine(t: Trip, today: string): HomeLine | null {
  const line = (rest: string) => ({ text: t.title, rest, to: tripPage(t) })
  if (today > t.last) return null
  if (today < t.first) return line(' starts tomorrow')
  if (today === t.first) return line(' starts today')
  if (today === t.last) return line(' ends today')
  return line(` until ${format(parseISO(t.last), apart(today, t.last) < 7 ? 'EEEE' : 'd MMMM')}`)
}
