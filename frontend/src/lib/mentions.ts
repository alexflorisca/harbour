// Naming a person, a note or a file while writing: typing @ in any box offers a list to pick from (MentionList).

import { useQuery, type QueryClient } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'
import { api, type Contact, type Mention, type Mentionable } from '../api'
import type { Written } from './mentionPlace'
import { contactPage, EVERYONE } from './people'

/** Someone or something that can be picked. */
export type Choice = { name: string; to: string } & ({ person: Contact } | { thing: Mentionable })

/** A name being typed, in one of the boxes on the page. */
export interface Typing {
  /** The box, and where in it the name starts. */
  box: object
  start: number
  words: string
  /** Begun with [[, which is for linking to a note, file or email. */
  things: boolean
  /** Where on the screen it is. */
  at: Written
  put: (choice: Choice) => void
}

const LONGEST = 60
const STARTED = /(?:^|[\s([{"'“‘])@((?:[\p{L}\p{N}][^@\n]*)?)$/u
const BRACKETS = /\[\[((?:[^\s[\]][^[\]\n]*)?)$/

/** The name being typed at the end of `before`, the words up to the cursor; `length` is all of it, with its @. */
export function nameAtEnd(before: string, brackets = false): { words: string; length: number; things: boolean } | null {
  const recent = before.slice(-LONGEST - 2)
  const linked = brackets ? BRACKETS.exec(recent) : null
  if (linked) return { words: linked[1], length: linked[1].length + 2, things: true }
  const named = STARTED.exec(recent)
  // Cut short, the first character isn't known to follow a space.
  if (!named || (named[0].startsWith('@') && recent.length < before.length)) return null
  return { words: named[1], length: named[1].length + 1, things: false }
}

const wordsOf = (text: string) => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []

/** Whether each word typed starts one of the name's. */
export function fits(typed: string, name: string) {
  const words = wordsOf(name)
  return wordsOf(typed).every((w) => words.some((n) => n.startsWith(w)))
}

const MOST_PEOPLE = 4
const MOST = 7

/** What to offer for the words typed: people first, whoever there is most email with at the top, then notes and files.
 * Nothing once a name is there whole with a space after it, or when nothing starts that way. */
export function choices({ words, things }: Pick<Typing, 'words' | 'things'>, people: Contact[], found: Mentionable[]): Choice[] {
  const first = (c: Contact) => Number(!!words && c.name.toLowerCase().startsWith(words.toLowerCase()))
  const who = things
    ? []
    : people
        // Someone known only by an address has no name to write.
        .filter((c) => c.name && !c.name.includes('@') && fits(words, c.name))
        .sort((a, b) => first(b) - first(a) || b.sent + b.received - a.sent - a.received)
  const what = found.filter((f) => fits(words, f.name))
  const typed = words.toLowerCase()
  if (/\s$/.test(typed) && [...who, ...what].some((x) => x.name.toLowerCase() === typed.trim())) return []
  // One entry for two people with one name would be a coin toss: both are there, told apart by what's beside them.
  return [
    ...who.slice(0, MOST_PEOPLE).map((person) => ({ name: person.name, to: contactPage(person.id), person })),
    ...what.map((thing) => ({ name: thing.name, to: thing.to, thing })),
  ].slice(0, MOST)
}

/** Everyone, once a name is being typed. */
export const useEveryone = (wanted: boolean) =>
  useQuery({ queryKey: [...EVERYONE, ''], queryFn: () => api.contacts(), enabled: wanted, staleTime: 60_000 }).data

/** After something was renamed: the server has put its new name wherever it was named (renames.py). `id` is the note
 * renamed, which is up to date already. */
export const renamed = (qc: QueryClient, id?: string) =>
  qc.invalidateQueries({
    predicate: ({ queryKey: [kind, which] }) => ['tasks', 'brief', 'calendar', 'item'].includes(kind as string) && (!id || which !== id),
  })

// ---------- what is being typed, wherever that is ----------

let typing: Typing | null = null
// The name last picked or waved away, which isn't offered again while the cursor stays after it.
let settled: Pick<Typing, 'box' | 'start'> | null = null
const listeners = new Set<() => void>()

function show(next: Typing | null) {
  if (next === typing) return
  typing = next
  listeners.forEach((l) => l())
}

/** Says what is being typed in a box now, or that no name is. */
export function typed(box: object, now: Omit<Typing, 'box'> | null) {
  if (!now) {
    if (settled?.box === box) settled = null
    if (typing?.box === box) show(null)
    return
  }
  if (settled?.box === box && settled.start === now.start) return
  settled = null
  show({ box, ...now })
}

/** Closes the list for the name being typed. */
export function settle() {
  if (typing) settled = { box: typing.box, start: typing.start }
  show(null)
}

/** Closes the list, as when the page moves under it. */
export const closeMentions = () => show(null)

export const isTyping = (box: object) => typing?.box === box

export const useTyping = () =>
  useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => typing,
  )

// ---------- names in what was written ----------

// Names picked since the app was opened, so a box can tell them from the words around them.
const picked = new Set<string>()

export const rememberPicked = (name: string) => void picked.add(name)

/** Where the names picked are in a text still being written. */
export function pickedIn(text: string): [number, number][] {
  const names = [...picked].sort((a, b) => b.length - a.length)
  const found: [number, number][] = []
  for (let at = text.indexOf('@'); at >= 0; at = text.indexOf('@', at + 1)) {
    const name = names.find((n) => text.startsWith(n, at + 1))
    if (name) found.push([at, at + 1 + name.length])
  }
  return found
}

/** What is left of a name picked, in a text that a character or more was just deleted from: the whole name goes at once.
 * `caret` is where the deletion left the cursor. */
export function leftOfPicked(before: string, after: string, caret: number): [number, number] | null {
  const gone = before.length - after.length
  if (gone <= 0 || before.slice(0, caret) + before.slice(caret + gone) !== after) return null
  for (const [start, end] of pickedIn(before)) {
    const left = [start < caret ? start : caret, end > caret + gone ? end - gone : Math.min(end, caret)] as [number, number]
    // Untouched, or gone already.
    if (left[1] - left[0] < end - start && left[1] > left[0]) return left
  }
  return null
}

/** The text with the names picked blanked out, so a date in a note's title isn't read as the task's; `back` puts them
 * into what is left of it. */
export function withoutPicked(text: string) {
  const names = pickedIn(text)
  let blank = text
  for (const [start, end] of names) blank = blank.slice(0, start) + '\uE000'.padEnd(end - start, '\uE001') + blank.slice(end)
  let n = 0
  return { blank, back: (left: string) => left.replace(/\uE000\uE001*/g, () => text.slice(...names[n++])) }
}

/** A text cut at the names in it. */
export function mentionParts(text: string, mentions: Mention[] = []): (string | { name: string; to: string })[] {
  const parts: (string | { name: string; to: string })[] = []
  let at = 0
  for (const m of mentions) {
    if (m.start < at || m.end > text.length) continue
    if (m.start > at) parts.push(text.slice(at, m.start))
    parts.push({ name: text.slice(m.start, m.end).replace(/^@/, ''), to: m.to })
    at = m.end
  }
  if (at < text.length) parts.push(text.slice(at))
  return parts
}
