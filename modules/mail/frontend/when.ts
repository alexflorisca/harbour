import { addDays, differenceInCalendarDays, format, nextMonday, parseISO, set } from 'date-fns'
import { saysYear } from '@/lib/year'

/** A moment to bring an email back, and what to call it. */
export interface When {
  label: string
  at: Date
}

const at = (day: Date, hours: number) => set(day, { hours, minutes: 0, seconds: 0, milliseconds: 0 })
export const MORNING = 8
const EVENING = 18

/** When an email kept for later can come back. */
export function laterChoices(now = new Date()): When[] {
  const tomorrow = at(addDays(now, 1), MORNING)
  const monday = at(nextMonday(now), MORNING)
  return [
    ...(now.getHours() < EVENING - 1 ? [{ label: 'This evening', at: at(now, EVENING) }] : []),
    { label: 'Tomorrow morning', at: tomorrow },
    // On a Sunday that is tomorrow.
    ...(+monday === +tomorrow ? [] : [{ label: now.getDay() === 1 ? 'Next Monday' : 'Monday morning', at: monday }]),
  ]
}

/** When to hear that nobody has answered, which takes people a few days. */
export const nudgeChoices = (now = new Date()): When[] => [
  { label: 'Tomorrow morning', at: at(addDays(now, 1), MORNING) },
  { label: 'In 3 days', at: at(addDays(now, 3), MORNING) },
  { label: 'In a week', at: at(addDays(now, 7), MORNING) },
]

/** A day picked from the calendar: its morning, or today its evening. Null once that has gone. */
export function onDay(iso: string, now = new Date()): Date | null {
  const day = parseISO(iso)
  return [at(day, MORNING), at(day, EVENING)].find((d) => d > now) ?? null
}

/** The day and hour, short, to go beside a choice: "Mon 08:00", or "4 Jan 08:00" further off. */
export const shortWhen = (d: Date, now = new Date()) => format(d, differenceInCalendarDays(d, now) < 7 ? 'EEE HH:mm' : 'd MMM HH:mm')

/** The same in a sentence: "tomorrow at 08:00", "on Monday at 08:00", "on 4 January at 08:00". */
export function whenWords(iso: string, now = new Date()): string {
  const d = new Date(iso)
  const days = differenceInCalendarDays(d, now)
  const day =
    days === 0
      ? 'today'
      : days === 1
        ? 'tomorrow'
        : days > 1 && days < 7
          ? `on ${format(d, 'EEEE')}`
          : `on ${format(d, saysYear(d, now) ? 'd MMMM yyyy' : 'd MMMM')}`
  return `${day} at ${format(d, 'HH:mm')}`
}
