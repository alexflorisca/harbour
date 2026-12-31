/** Dates and short lines, as the app words them. No Raycast in here, so it can be tested on its own. */
import type { Action, AskSource, CalendarEvent, Habit, Item, Part, Task } from './types'

const two = (n: number) => String(n).padStart(2, '0')

/** A day as the server writes it, by this computer's clock. */
export const isoDay = (d = new Date()) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`

export function daysFrom(count: number, from = new Date()): string {
  return isoDay(new Date(from.getFullYear(), from.getMonth(), from.getDate() + count))
}

/** Midday, so that no change of the clocks can make it the day before. */
const midday = (day: string) => new Date(`${day}T12:00:00`)
const daysUntil = (day: string, now: Date) => Math.round((midday(day).getTime() - midday(isoDay(now)).getTime()) / 86_400_000)

/** "Today", "Tomorrow", "Fri", "14 Dec" or "14 Dec 2027": as short as is still clear. */
export function dayLabel(day: string, now = new Date()): string {
  const away = daysUntil(day, now)
  if (away === 0) return 'Today'
  if (away === 1) return 'Tomorrow'
  if (away === -1) return 'Yesterday'
  const d = midday(day)
  if (away > 1 && away < 7) return d.toLocaleDateString('en-GB', { weekday: 'short' })
  const year = d.getFullYear() === now.getFullYear() ? undefined : 'numeric'
  return d.toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    year,
  })
}

/** "Today", "Tomorrow" or "Friday 14 December", over a day's events. */
export function dayHeading(day: string, now = new Date()): string {
  const away = daysUntil(day, now)
  if (away === 0 || away === 1) return dayLabel(day, now)
  return midday(day).toLocaleDateString('en-GB', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  })
}

export const whenLabel = (t: { due?: string | null; time?: string | null }, now = new Date()) =>
  t.due ? [dayLabel(t.due, now), t.time].filter(Boolean).join(', ') : ''

const UNITS: Record<string, string> = {
  d: 'day',
  w: 'week',
  m: 'month',
  y: 'year',
}
const ONE: Record<string, string> = {
  '1d': 'Daily',
  '1w': 'Weekly',
  '2w': 'Fortnightly',
  '1m': 'Monthly',
  '1y': 'Yearly',
  wd: 'Weekdays',
}
export const repeatLabel = (repeat: string) => ONE[repeat] ?? `Every ${parseInt(repeat)} ${UNITS[repeat.slice(-1)]}s`

const clock = (d: Date) => `${two(d.getHours())}:${two(d.getMinutes())}`

/** "10:30 – 11:00", in this computer's time zone. */
export const eventTimes = (e: Pick<CalendarEvent, 'all_day' | 'start' | 'end'>) =>
  e.all_day ? 'All day' : `${clock(new Date(e.start))} – ${clock(new Date(e.end))}`

/** The events that aren't over yet. All-day ones last until the day is. */
export const stillToCome = <T extends Pick<CalendarEvent, 'all_day' | 'end'>>(events: T[], now = new Date()) =>
  events.filter((e) => e.all_day || new Date(e.end) > now)

/** "in 25 min", "at 15:00" or "now", for the menu bar. */
export function untilLabel(start: string, now = new Date()): string {
  const minutes = Math.ceil((new Date(start).getTime() - now.getTime()) / 60_000)
  if (minutes <= 0) return 'now'
  return minutes < 60 ? `in ${minutes} min` : `at ${clock(new Date(start))}`
}

export const shorten = (text: string, most: number) => (text.length > most ? text.slice(0, most - 1).trimEnd() + '…' : text)

export const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`

/** Tasks by when they are for, leaving out what is empty. */
export function byWhen(tasks: Task[], now = new Date()): { title: string; tasks: Task[] }[] {
  const today = isoDay(now)
  const groups: [string, (t: Task) => boolean][] = [
    ['Overdue', (t) => !!t.due && t.due < today],
    ['Today', (t) => t.due === today],
    ['Upcoming', (t) => !!t.due && t.due > today],
    ['No Date', (t) => !t.due],
  ]
  const soonest = (a: Task, b: Task) =>
    (a.due ?? '').localeCompare(b.due ?? '') || (a.time ?? '24').localeCompare(b.time ?? '24') || (a.priority || 4) - (b.priority || 4)
  return groups.map(([title, is]) => ({ title, tasks: tasks.filter(is).sort(soonest) })).filter((g) => g.tasks.length)
}

/** What there is to buy, in the order of the shop. */
export function byAisle(tasks: Task[]): { title: string; tasks: Task[] }[] {
  const aisles = new Map<string, { at: number; tasks: Task[] }>()
  for (const t of tasks) {
    const { name, at } = t.aisle ?? { name: 'Other', at: 999 }
    const aisle = aisles.get(name) ?? { at, tasks: [] }
    aisle.tasks.push(t)
    aisles.set(name, aisle)
  }
  return [...aisles].sort(([, a], [, b]) => a.at - b.at).map(([title, { tasks }]) => ({ title, tasks }))
}

/** "Milk, 6 eggs, bread" as three things. Commas and lines only: "mac and cheese" is one. */
export const things = (text: string) =>
  text
    .split(/[,\n]/)
    .map((t) => t.trim())
    .filter(Boolean)

const TIMES: Part[] = ['morning', 'afternoon', 'evening']
/** A habit once for each time of day it is for, and whether that was done on `day`. */
export function habitRows(habits: Habit[], day: string): { habit: Habit; part: Part | null; done: boolean }[] {
  return habits.flatMap((habit) => {
    const parts = TIMES.filter((t) => habit.time.split(',').includes(t))
    const whole = habit.days.includes(day)
    if (parts.length < 2) return [{ habit, part: parts[0] ?? null, done: whole }]
    return parts.map((part) => ({
      habit,
      part,
      done: whole || !!habit.parts?.[day]?.includes(part),
    }))
  })
}

/** The Monday of the week `now` is in. */
export const monday = (now = new Date()) => daysFrom(-((now.getDay() + 6) % 7), now)

/** What an action will be saved as: "Task · Tomorrow, 15:00 · #Home". */
export function actionLine(a: Action, now = new Date()): string {
  if (a.type === 'task')
    return [whenLabel(a, now), a.repeat && repeatLabel(a.repeat), a.list && `#${a.list}`, a.priority && `Priority ${a.priority}`]
      .filter(Boolean)
      .join(' · ')
  if (a.type === 'note') return a.into ? `Adds to “${a.into.title || 'Untitled'}”` : a.title ? `New note, “${a.title}”` : 'New note'
  return a.detail ?? ''
}

export const kindOf = (a: Action) => (a.type === 'module' ? (a.kind ?? '') : a.type)
export const kindLabel = (a: Action) => (a.type === 'module' ? (a.label ?? '') : a.type === 'note' ? 'Note' : 'Task')

/** The same words kept as something else. */
export function savedAs(kind: string, label: string, text: string): Action {
  if (kind === 'task')
    return {
      type: 'task',
      text,
      due: null,
      time: null,
      repeat: null,
      list: null,
      priority: 0,
    }
  if (kind === 'note') return { type: 'note', text }
  return { type: 'module', kind, label, text }
}

/** Markdown that shows `text` as it is. */
export const plainly = (text: string) => text.replace(/([\\`*_{}[\]()#+\-!|<>~])/g, '\\$1')

/** Unseen, and never breaks a line. Between two characters that mean something in Markdown together, it leaves them as words. */
const APART = '\u2060'

/**
 * Markdown that loads no pictures. Raycast fetches them by itself, which tells whoever sent an email that it was read.
 * Without its "![" or its opening "<", no way of writing one is left, whatever comes before it or further down. A
 * backslash wouldn't do: one already there would undo it.
 */
export const noPictures = (markdown: string) =>
  markdown.replace(/!(?=\[)/g, `!${APART}`).replace(/<(?=[a-z/!?])(?!(?:https?:\/\/|mailto:)[^\s<>]*>)/gi, `<${APART}`)

/**
 * An answer's Markdown with no links or pictures of its own, as in the app: a source someone else wrote could have
 * talked the AI into an address with words from other notes in it.
 */
export const noLinks = (answer: string) =>
  answer
    .replace(/\](?=[(:])/g, `]${APART}`)
    .replace(/<(?=\S)/g, `<${APART}`)
    .replace(/:(?=\/\/)/g, `:${APART}`)
    .replace(/\bwww(?=\.)/gi, `$&${APART}`)

/** An answer to show: its [2]s lead to what they cite, and nothing else leads anywhere or loads. */
export const answerShown = (answer: string, sources: AskSource[], url: (s: AskSource) => string) =>
  noPictures(withLinks(noLinks(answer), sources, url))

/** An answer with its [2]s leading to what they cite. */
export const withLinks = (answer: string, sources: AskSource[], url: (s: AskSource) => string) =>
  answer.replace(/\[(\d+)\](?!\()/g, (as, n) => {
    const s = sources.find((s) => s.n === Number(n))
    return s ? `[\\[${n}\\]](${url(s).replace(/\(/g, '%28').replace(/\)/g, '%29')})` : as
  })

/** What a list says under an item's title: where the search found it, or how it begins. */
export function snippet(item: Item, [open, close]: [string, string] = ['', '']): string {
  let text = item.snippet || item.preview || ''
  if (open) text = text.split(open).join('').split(close).join('')
  return text.replace(/\s+/g, ' ').trim()
}

/** What was typed as the address, as one to ask: with https unless it is this computer, and no page after it. */
export function cleanAddress(typed: string): string {
  const said = typed.trim()
  const full = /^https?:\/\//i.test(said) ? said : `${/^(localhost|127\.0\.0\.1|\[::1\])(:|\/|$)/i.test(said) ? 'http' : 'https'}://${said}`
  return new URL(full).origin
}

/** Server-sent events out of the text of a stream, and what is left of one still arriving. */
export function readEvents(buffer: string): {
  events: { type: string; data: unknown }[]
  rest: string
} {
  const pieces = buffer.split('\n\n')
  const rest = pieces.pop() ?? ''
  const events = pieces.flatMap((raw) => {
    const type = raw.match(/^event: (.*)$/m)?.[1]
    const data = raw.match(/^data: (.*)$/m)?.[1]
    return type && data !== undefined ? [{ type, data: JSON.parse(data) as unknown }] : []
  })
  return { events, rest }
}
