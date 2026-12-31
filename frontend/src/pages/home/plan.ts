import { parseISO } from 'date-fns'
import type { CalendarEvent, Task } from '../../api'
import type { TodayEntry } from '../../components/MostImportant'

/**
 * Which of today's things fit in the day around what's in the calendar. The Today widget has the same from the server:
 * `backend/app/day_plan.py`, which says why each number is what it is. Both are tested on backend/tests/day_plans.json.
 */

const DAY_STARTS = 8
const DAY_ENDS = 21
const AROUND_AN_EVENT = 15
const SHARE = 0.5
const MOST = 5
const FEW = 3
const USUAL = 30

/** What is known of a thing to do, for planning. */
export interface Effort {
  minutes: number
  due: string | null
  time?: string | null
  repeat?: string | null
  priority?: number
  shared_by?: string | null
  reminder?: boolean
}

export const effortOf = (e: TodayEntry): Effort =>
  e.kind === 'task' ? { ...e.task, minutes: e.task.minutes ?? USUAL } : { minutes: USUAL, due: e.reminder.due, reminder: true }

type Hours = Pick<CalendarEvent, 'start' | 'end' | 'all_day'>

/** How many minutes of the rest of the day could go on tasks. Counted from the last half hour, so it stays put a while. */
export function room(events: Hours[], now: Date): number {
  const minuteOf = (d: Date) => (d.getTime() - new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()) / 60_000
  const end = DAY_ENDS * 60
  let at = Math.max(Math.floor(minuteOf(now) / 30) * 30, DAY_STARTS * 60)
  let free = 0
  const busy = events
    .filter((e) => !e.all_day)
    .map((e) => [minuteOf(parseISO(e.start)) - AROUND_AN_EVENT, minuteOf(parseISO(e.end)) + AROUND_AN_EVENT])
    .sort((a, b) => a[0] - b[0])
  for (const [begins, ends] of busy) {
    free += Math.max(Math.min(begins, end) - at, 0)
    at = Math.max(at, ends)
  }
  return (free + Math.max(end - at, 0)) * SHARE
}

/** Whether it belongs to today, so it's never offered for another day. */
export const isFixed = (e: Effort, today: string) => !!(e.reminder || e.repeat || e.priority === 1 || e.shared_by || (e.time && e.due === today))

export interface Plan<T> {
  /** Everything, with what to do today first. */
  order: T[]
  /** How many of those are for today. */
  today: number
  /** Which of the rest could go to another day. */
  others: T[]
  /** Whether there was room for any of them. */
  roomy: boolean
}

/**
 * The day's entries, given most important first, split into what fits and the rest. Null when they all fit. Where the
 * person `chose` the order it stays as it is, and what fits is as many from the top as there's room for.
 */
export function planDay<T>(
  entries: T[],
  effort: (e: T) => Effort,
  events: Hours[],
  now: Date,
  today: string,
  chose = false,
): Plan<T> | null {
  let left = room(events, now)
  const sized = entries.map((entry) => ({ entry, ...effort(entry) }))
  if (sized.length <= FEW || sized.reduce((sum, e) => sum + e.minutes, 0) <= left) return null
  const kept = new Set<(typeof sized)[number]>()
  const keep = (e: (typeof sized)[number]) => {
    kept.add(e)
    left -= e.minutes
  }
  if (chose) {
    for (const e of sized) {
      if (kept.size >= MOST || e.minutes > left) break
      keep(e)
    }
  } else {
    for (const e of sized) if (isFixed(e, today)) keep(e)
    for (const e of sized) if (!kept.has(e) && kept.size < MOST && e.minutes <= left) keep(e)
  }
  const roomy = kept.size > 0
  if (!roomy) kept.add(sized[0])
  const rest = sized.filter((e) => !kept.has(e))
  return {
    order: [...sized.filter((e) => kept.has(e)), ...rest].map((e) => e.entry),
    today: kept.size,
    others: rest.filter((e) => !isFixed(e, today)).map((e) => e.entry),
    roomy,
  }
}

/** What Home shows of a plan before it's unfolded: all that fits, unless so much belongs to today that it's a list again. */
export const shownOf = (plan: Plan<unknown> | null) => (plan && plan.today <= MOST ? plan.today : FEW)

/** "These 3 fit around your calendar." Nothing to say when what fits isn't exactly what is shown. */
export function fitLine(plan: Plan<unknown>, eventsToCome: boolean): string | null {
  if (plan.today !== shownOf(plan)) return null
  if (!plan.roomy) return 'There isn’t much room left today.'
  const these = plan.today === 1 ? 'This one fits' : `These ${plan.today} fit`
  return eventsToCome ? `${these} around your calendar.` : `${these} in what’s left of the day.`
}

/** The button that puts off what doesn't fit. */
export function moveOthersLabel(plan: Plan<unknown>): string {
  const n = plan.others.length
  const all = plan.order.length - shownOf(plan) === n
  if (!all) return `Move ${n} of the others to tomorrow`
  return n === 1 ? 'Move the other one to tomorrow' : `Move the other ${n} to tomorrow`
}

const CALL_FROM = 9
const CALL_UNTIL = 18
const SHORTEST_GAP = 20
const LONGEST_GAP = 180

/** A call to make in the gap before the next event: the most important of today's, at an hour people answer. */
export function callForNow(entries: TodayEntry[], timed: CalendarEvent[], now: Date): Task | null {
  if (now.getHours() < CALL_FROM || now.getHours() >= CALL_UNTIL || !timed.length) return null
  const gap = Math.min(...timed.map((e) => parseISO(e.start).getTime() - now.getTime())) / 60_000
  if (gap < SHORTEST_GAP || gap > LONGEST_GAP) return null
  const call = entries.find((e) => e.kind === 'task' && e.task.call && !e.task.time && (e.task.minutes ?? USUAL) < gap)
  return call?.kind === 'task' ? call.task : null
}
