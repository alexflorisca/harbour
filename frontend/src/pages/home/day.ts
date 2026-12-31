import { format, isSameDay, parseISO } from 'date-fns'
import type { CalendarEvent, Reminder, Task } from '../../api'
import { dueOf, priorityOf, type TodayEntry } from '../../components/MostImportant'
import type { HomeLine } from '../../module'
import { eventPage } from '../../lib/events'
import { SHOP_DONE } from '../../lib/shop'
import { plural } from '../../lib/format'
import { daysUntil } from '../../lib/tasks'

export function greeting(hour: number) {
  if (hour >= 5 && hour < 12) return 'Good morning'
  if (hour >= 12 && hour < 18) return 'Good afternoon'
  if (hour >= 18 && hour < 22) return 'Good evening'
  return 'Good night'
}

const taskEntry = (task: Task): TodayEntry => ({ kind: 'task', task })
const reminderEntry = (reminder: Reminder): TodayEntry => ({ kind: 'reminder', reminder })

export function isCarriedOver(e: TodayEntry): boolean {
  const due = dueOf(e)
  return !!due && daysUntil(due) < 0
}

/** Today's things by priority, and what was carried over first among equals: the suggestion for what matters most until the user reorders. */
export function suggestedOrder(tasks: Task[], reminders: Reminder[]): TodayEntry[] {
  const rank = (e: TodayEntry) => priorityOf(e) * 2 + (isCarriedOver(e) ? 0 : 1)
  return [...tasks.map(taskEntry), ...reminders.map(reminderEntry)].sort((a, b) => rank(a) - rank(b))
}

/** "2 tasks", or "2 things" when some of them are reminders. */
const counted = (entries: TodayEntry[]) => plural(entries.length, entries.every((e) => e.kind === 'task') ? 'task' : 'thing')

/** Says how many there are in all, so the few shown aren't taken for everything, or the other way round. */
export const forToday = (entries: TodayEntry[]) => `${counted(entries)} for today`

/** The button that puts off what was carried over. "Older" tells those apart when others are due today as well. */
export function moveLabel(carried: TodayEntry[], all: TodayEntry[]): string {
  const [count, noun] = counted(carried).split(' ')
  return `Move ${count} ${carried.length < all.length ? 'older ' : ''}${noun} to tomorrow`
}

/** Today's timed events that haven't ended, soonest first. */
export function stillToCome(events: CalendarEvent[], now: Date): CalendarEvent[] {
  return events.filter((e) => !e.all_day && parseISO(e.end) > now).sort((a, b) => Date.parse(a.start) - Date.parse(b.start))
}

/** Words, or a thing to open. */
export type Piece = string | { text: string; to: string }

const named = (e: CalendarEvent): Piece => ({ text: e.title, to: eventPage(e) })

function startsAt(e: CalendarEvent, now: Date): string {
  const minutes = Math.round((Date.parse(e.start) - now.getTime()) / 60_000)
  if (minutes < 1) return ' now'
  return minutes < 60 ? ` in ${plural(minutes, 'minute')}` : ` at ${format(parseISO(e.start), 'HH:mm')}`
}

interface Day {
  now: Date
  events: CalendarEvent[]
  /** Whether the calendar was there to ask, so that no events means nothing is on. */
  calendar: boolean
  /** How many tasks and reminders today still holds. */
  due: number
  /** How many tasks were ticked today, once the day is far enough along to look back on. */
  done: number
  /** Whether the food shop was done today, which isn't among them. */
  shop?: boolean
  lines: HomeLine[]
  /** A call there is time for before the next event. */
  call?: Task | null
}

/** "Call @Sam Reed." as the end of a sentence: "call Sam Reed". */
const inSentence = (text: string) => (text.charAt(0).toLowerCase() + text.slice(1)).replace(/(^|\s)@(?=\S)/g, '$1').replace(/[.!]+$/, '')

/** What is left of today, in a few short sentences: what's on, what's next, and what modules have to say. All-day
 * events are left out: a holiday needs no reminder while it's happening. */
export function daySentences({ now, events, calendar, due, done, shop, lines, call }: Day): Piece[][] {
  const out: Piece[][] = []
  const timed = stillToCome(events, now)
  const under = timed.filter((e) => parseISO(e.start) <= now)
  const [next, ...later] = timed.filter((e) => parseISO(e.start) > now)

  if (under.length) {
    const end = parseISO(under[0].end)
    out.push([named(under[0]), isSameDay(end, now) ? ` until ${format(end, 'HH:mm')}.` : ' until tomorrow.'])
  }
  if (next)
    out.push([
      ...(under.length ? ['Then '] : []),
      named(next),
      startsAt(next, now) + (later.length ? ', and ' : '.'),
      ...(later.length ? [{ text: `${later.length} more`, to: '/calendar' }, ' after that.'] : []),
    ])
  if (call) out.push(['You have time now to ', { text: inSentence(call.text), to: `/tasks?task=${call.id}` }, '.'])
  for (const l of lines) out.push([{ text: l.text, to: l.to }, `${l.rest}.`])

  if (!out.length && !due) out.push([now.getHours() >= 17 ? 'A clear evening.' : 'A clear day.'])
  else if (calendar && !timed.length && !events.some((e) => e.all_day))
    out.unshift([`Nothing ${events.length ? 'else ' : ''}in the calendar today.`])
  if (done) out.push([`${plural(done, 'thing')} done today.`])
  if (shop) out.push([SHOP_DONE])
  return out
}
