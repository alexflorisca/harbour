import { format, isSameDay, parseISO } from 'date-fns'
import type { CalendarEvent, Reminder, Task } from '../../api'
import { dueOf, priorityOf, type TodayEntry } from '../../components/MostImportant'
import type { HomeLine } from '../../module'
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

/** Something done today, and what it opens. */
export interface Done {
  text: string
  to: string
}

/** From here the evening looks back on the day rather than ahead. */
export const EVENING = 17
/** What can wait is left for tomorrow, and dinner needs no more saying. */
export const LATE = 19
const NIGHT = 22
/** This many things in the calendar are a busy day. */
const BUSY = 3
/** No more than this to do leaves a day clear. */
const LITTLE = 3
/** This many things done are worth saying so. */
const A_GOOD_DAY = 4
/** The most named of what was done, unless one more is all there is. */
const NAMED = 2
const LONGEST_NAME = 40

const time = (iso: string) => format(parseISO(iso), 'HH:mm')

/** When an event is: its start, or "Now" for one that is on. */
export const startOf = (e: CalendarEvent, now: Date) => (parseISO(e.start) <= now ? 'Now' : time(e.start))

/** What helps beside an event: when the one that is on ends, how soon the next is within the hour, or else where. */
export function besideEvent(e: CalendarEvent, now: Date): string {
  const minutes = Math.round((Date.parse(e.start) - now.getTime()) / 60_000)
  if (parseISO(e.start) <= now) return isSameDay(parseISO(e.end), now) ? `until ${time(e.end)}` : 'until tomorrow'
  if (minutes < 1) return 'now'
  if (minutes < 60) return `in ${plural(minutes, 'minute')}`
  const place = e.location?.split(/[,\n]/)[0].trim() ?? ''
  // The address of a call says nothing to read.
  return /^https?:/i.test(place) ? '' : place
}

/** The first thing at a time tomorrow, among tomorrow's events. One that goes on overnight has started already. */
export const firstTomorrow = (events: CalendarEvent[], now: Date): CalendarEvent | undefined =>
  events.filter((e) => !e.all_day && !isSameDay(parseISO(e.start), now)).sort((a, b) => Date.parse(a.start) - Date.parse(b.start))[0]

interface Day {
  now: Date
  events: CalendarEvent[]
  /** Whether the calendar was there to ask, so that no events means nothing is on. */
  calendar: boolean
  /** How many tasks and reminders today still holds. */
  due: number
  /** What was done today, told once the evening looks back on it. */
  done: Done[]
  lines: HomeLine[]
  /** A call there is time for before the next event. */
  call?: Task | null
}

const plain = (text: string) => text.replace(/(^|\s)@(?=\S)/g, '$1').replace(/[.!]+$/, '')

/** "Call @Sam Reed." as the end of a sentence: "call Sam Reed". */
const inSentence = (text: string) => plain(text.charAt(0).toLowerCase() + text.slice(1))

/** Dishes named after a place keep their capital in the middle of a sentence. */
const OF_A_PLACE =
  /^(african|american|asian|basque|belgian|brazilian|british|cajun|caribbean|chinese|cornish|cuban|danish|dutch|english|french|german|greek|hungarian|indian|indonesian|irish|italian|jamaican|japanese|korean|lebanese|malaysian|mediterranean|mexican|moroccan|persian|peruvian|polish|portuguese|russian|scottish|sicilian|spanish|swedish|swiss|thai|turkish|tuscan|vietnamese|welsh)\b/i

/** "Mushroom risotto" after "with": "mushroom risotto". A name keeps its capital. */
const afterWith = (text: string) =>
  OF_A_PLACE.test(text) || /^\S+[’']s\b/.test(text) || /^\S*[A-Z]\S*[A-Z]|\s[A-Z]/.test(text)
    ? text
    : text.charAt(0).toLowerCase() + text.slice(1)

const shortened = (text: string) => (text.length > LONGEST_NAME ? `${text.slice(0, LONGEST_NAME).replace(/\s+\S*$/, '')}…` : text)

/** "Food shop, Ring the plumber and 6 more done", without a full stop. */
export function doneWords(done: Done[]): Piece[] {
  const shown = done.length <= NAMED + 1 ? done : done.slice(0, NAMED)
  const names: Piece[] = shown.map(({ text, to }) => ({ text: shortened(plain(text)), to }))
  if (shown.length < done.length) names.push({ text: `${done.length - shown.length} more`, to: '/tasks' })
  return [...names.flatMap((n, i) => (i === 0 ? [n] : [i === names.length - 1 ? ' and ' : ', ', n])), ' done']
}

/** What was done today, as Home names it: the food shop, then tasks and small things by turns. Steps of a task that is
 * done are part of it. */
export function doneThings(tasks: Task[], shop: boolean, small: Done[]): Done[] {
  const ids = new Set(tasks.map((t) => t.id))
  const own = tasks.filter((t) => !t.parent_id || !ids.has(t.parent_id)).map((t) => ({ text: t.text, to: `/tasks?task=${t.id}` }))
  const mixed = Array.from({ length: Math.max(own.length, small.length) }, (_, i) => [own[i], small[i]]).flat()
  return [...(shop ? [{ text: SHOP_DONE.replace(/ done\.$/, ''), to: '/shopping' }] : []), ...mixed.filter((d) => !!d)]
}

/** What the calendar still has in store, without naming it: that is listed below. */
function ahead(timed: CalendarEvent[], earlier: boolean, now: Date): string {
  const end = timed.reduce((last, e) => (Date.parse(e.end) > Date.parse(last) ? e.end : last), timed[0].end)
  const early = isSameDay(parseISO(end), now) && time(end) <= `${LATE}:00`
  if (timed.length >= BUSY && early) return `Busy until ${time(end)}, then the rest of the day is yours.`
  const things = timed.length === 1 ? 'One thing' : `${timed.length} things`
  const free = timed.length > 1 && early ? `, and free from ${time(end)}` : ''
  return `${things} ${earlier ? 'left ' : ''}on today${free}.`
}

/** The shape of the day in a few short sentences: how full it is and what modules have to say, and in the evening what
 * was done. All-day events are left out: a holiday needs no reminder while it's happening. */
export function daySentences({ now, events, calendar, due, done, lines, call }: Day): Piece[][] {
  const hour = now.getHours()
  const evening = hour >= EVENING
  const timed = stillToCome(events, now)
  const said = lines.filter((l) => !l.with || hour < LATE)
  const out: Piece[][] = []

  /** Ends a sentence with what goes "with" it, such as dinner. */
  const withLine = (sentence: string): Piece[] => {
    const at = said.findIndex((l) => l.with)
    if (at < 0) return [`${sentence}.`]
    const [l] = said.splice(at, 1)
    return [`${sentence}, with `, { text: afterWith(l.text), to: l.to }, `${l.rest}.`]
  }

  if (evening) {
    const free = !timed.length && (calendar || !due)
    const night = hour >= NIGHT
    if (done.length >= A_GOOD_DAY) out.push([timed.length ? 'A good day so far.' : 'That was a good day.'], [...doneWords(done), '.'])
    else if (done.length) out.push([...doneWords(done), free && !night ? ', and the evening is yours.' : '.'])
    else if (free && !night) out.push(withLine('The evening is yours'))
    if (timed.length) out.push([ahead(timed, true, now)])
    else if (night) out.push(['Sleep well.'])
  } else if (timed.length) {
    out.push([
      ahead(
        timed,
        events.some((e) => !e.all_day && !timed.includes(e)),
        now,
      ),
    ])
  } else if (!due || (calendar && !events.some((e) => e.all_day))) {
    // On a trip, a day with nothing in the calendar isn't a clear one.
    const clear = due <= LITTLE && said.every((l) => l.with)
    if (clear) out.push(withLine(events.some((e) => !e.all_day) ? 'The rest of the day is yours' : 'A clear day'))
    else if (calendar) out.push([`Nothing ${events.length ? 'else ' : ''}in the calendar today.`])
  }
  if (call) out.push(['You have time now to ', { text: inSentence(call.text), to: `/tasks?task=${call.id}` }, '.'])
  for (const l of said) out.push([{ text: l.text, to: l.to }, `${l.rest}.`])
  return out
}
