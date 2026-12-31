import type { Contact } from '../../api'
import type { Waiting } from '../../module'
import { called } from './birthdays'

/** The most named at once. */
const MOST = 2

export interface Waiter {
  name: string
  link: string
}

/** Who has waited longest for a reply, by the name they go by here, and how many more there are. */
export function waiters(waiting: Waiting[], people: Contact[]): { first: Waiter[]; more: number } {
  const all: Waiter[] = []
  const seen = new Set<string>()
  for (const w of waiting) {
    const person = people.find((p) => p.emails.includes(w.address))
    const id = person?.id ?? w.address
    if (seen.has(id)) continue
    seen.add(id)
    all.push({ name: person ? called(person) : w.name, link: w.link })
  }
  // "And 1 other" takes the room of a name.
  const first = all.length > MOST + 1 ? all.slice(0, MOST) : all
  return { first, more: all.length - first.length }
}
