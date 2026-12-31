import { differenceInCalendarDays, format } from 'date-fns'
import type { Contact } from '../../api'

/** How long ago still counts as lately, in days. */
const LATELY = 60
/** The most people listed under Lately, and the most out on the water. */
const LISTED = 8
const BOATS = 5

const daysAgo = (iso: string, now: Date) => differenceInCalendarDays(now, new Date(iso))

/** People there has been email with in the last two months, the latest first. */
export function lately(people: Contact[], now = new Date()): Contact[] {
  return people
    .filter((p) => p.last_at && daysAgo(p.last_at, now) <= LATELY)
    .sort((a, b) => new Date(b.last_at!).getTime() - new Date(a.last_at!).getTime())
    .slice(0, LISTED)
}

export interface Boat {
  person: Contact
  /** What's on the sail: a first name, with an initial when two people share it. */
  name: string
}

/** Who has a boat: the latest people to have both written and been written to, whose first name is known. */
export function boats(near: Contact[]): Boat[] {
  const out = near.filter((p) => p.given && p.sent && p.received).slice(0, BOATS)
  return out.map((person) => {
    const shared = out.some((p) => p !== person && p.given === person.given)
    return { person, name: shared && person.family ? `${person.given} ${person.family.charAt(0)}` : person.given }
  })
}

/** When there was last email with someone: "Emailed today", "Emailed on Monday", "Emailed 3 weeks ago". */
export function emailed(iso: string, now = new Date()): string {
  const days = daysAgo(iso, now)
  if (days <= 0) return 'Emailed today'
  if (days === 1) return 'Emailed yesterday'
  if (days < 7) return `Emailed on ${format(new Date(iso), 'EEEE')}`
  if (days < 14) return 'Emailed last week'
  return `Emailed ${Math.floor(days / 7)} weeks ago`
}
