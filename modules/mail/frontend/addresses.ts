import type { Person } from './api'

/** One address line (To, Cc or Bcc): the people in it, and what is typed but not yet made into one. */
export interface Line {
  people: Person[]
  draft: string
}

export const line = (people: Person[] = []): Line => ({ people, draft: '' })

const ONE = /(?:"([^"]*)"|([^"<>,;\n]*?))\s*<\s*([^\s<>,;"@]+@[^\s<>,;"@]+)\s*>|([^\s<>,;"@]+@[^\s<>,;"@]+)/g
const ADDRESS = /^[^\s@.]+(\.[^\s@.]+)*@[^\s@.]+(\.[^\s@.]+)+$/

/** The people in typed or pasted text, such as `Sam <sam@example.com>, ann@example.com`. Null when any part of it isn't one. */
export function parsePeople(text: string): Person[] | null {
  const people: Person[] = []
  const rest = text.replace(ONE, (_, quoted?: string, bare?: string, angled?: string, plain?: string) => {
    people.push({ name: (quoted ?? bare ?? '').trim(), address: (angled ?? plain)! })
    return ''
  })
  return /[^\s,;]/.test(rest) || people.some((p) => !ADDRESS.test(p.address)) ? null : people
}

/** The line with these people added, each address once. */
export function withPeople(l: Line, more: Person[], draft = ''): Line {
  const have = new Set(l.people.map((p) => p.address.toLowerCase()))
  const fresh = more.filter((p) => {
    const a = p.address.toLowerCase()
    return !have.has(a) && !!have.add(a)
  })
  return { people: [...l.people, ...fresh], draft }
}

/** The line with what is typed made into people, or left as it is when it isn't an address yet. */
export function settle(l: Line): Line {
  const typed = parsePeople(l.draft)
  return typed ? withPeople(l, typed) : l
}
