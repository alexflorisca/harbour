import {
  addDays,
  addMonths,
  addWeeks,
  addYears,
  differenceInCalendarMonths,
  differenceInCalendarWeeks,
  format,
  parseISO,
  startOfMonth,
  startOfWeek,
  startOfYear,
} from 'date-fns'
import { saysYear } from '@/lib/year'
import type { Entry } from './api'

/** "Today", "Yesterday", "Monday 15 December", and the year once that is long ago. */
export function dayName(day: string, today: string): string {
  if (day === today) return 'Today'
  const d = parseISO(day)
  if (day === format(addDays(parseISO(today), -1), 'yyyy-MM-dd')) return 'Yesterday'
  return format(d, saysYear(d, parseISO(today)) ? 'EEEE d MMMM yyyy' : 'EEEE d MMMM')
}

/** Entries, already newest first, gathered under their days. */
export function byDay(entries: Entry[]): { day: string; entries: Entry[] }[] {
  const days: { day: string; entries: Entry[] }[] = []
  for (const e of entries) {
    if (days.at(-1)?.day !== e.day) days.push({ day: e.day, entries: [] })
    days.at(-1)!.entries.push(e)
  }
  return days
}

const MOST_WEEKS = 26
const MOST_MONTHS = 36

/** The time from `since` to `today` in weeks, in months past half a year or in years past three, and whether any of `days`
 * falls in each: when a pattern showed up. */
export function timeline(days: string[], since: string, today: string): boolean[] {
  const [from, to] = [parseISO(since), parseISO(today)]
  const [start, step] =
    differenceInCalendarWeeks(to, from, { weekStartsOn: 1 }) < MOST_WEEKS
      ? [startOfWeek(from, { weekStartsOn: 1 }), addWeeks]
      : differenceInCalendarMonths(to, from) < MOST_MONTHS
        ? [startOfMonth(from), addMonths]
        : [startOfYear(from), addYears]
  const steps: boolean[] = []
  for (let n = 0; ; n++) {
    const [begin, end] = [n, n + 1].map((k) => format(step(start, k), 'yyyy-MM-dd'))
    if (begin > today) return steps
    steps.push(days.some((d) => d >= begin && d < end))
  }
}
