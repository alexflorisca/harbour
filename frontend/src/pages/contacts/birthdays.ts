import { addDays, format, startOfDay } from 'date-fns'
import type { Contact } from '../../api'
import { nameOf } from '../../lib/people'

/** How far ahead a birthday is mentioned: a week from now would be named by today's own weekday. */
const AHEAD = 6
/** The most said at once. */
const MOST = 2

/** What someone is called in passing. */
export const called = (c: Pick<Contact, 'given' | 'name' | 'emails'>) => c.given || nameOf(c)

export interface Birthday {
  person: Contact
  /** "today", "tomorrow" or "on Friday". */
  when: string
  /** How many days away: 0 is today. */
  days: number
}

/** Birthdays from today to six days from now, the soonest first. */
export function birthdays(people: Contact[], now = new Date()): Birthday[] {
  const out: Birthday[] = []
  for (let n = 0; n <= AHEAD; n++) {
    const day = addDays(startOfDay(now), n)
    const dates = [format(day, 'MM-dd')]
    // Someone born on 29 February has it on the 28th in other years.
    if (dates[0] === '02-28' && format(addDays(day, 1), 'MM-dd') === '03-01') dates.push('02-29')
    const when = n === 0 ? 'today' : n === 1 ? 'tomorrow' : `on ${format(day, 'EEEE')}`
    out.push(...people.filter((p) => p.birthday && dates.includes(p.birthday.slice(-5))).map((person) => ({ person, when, days: n })))
  }
  return out.slice(0, MOST)
}
