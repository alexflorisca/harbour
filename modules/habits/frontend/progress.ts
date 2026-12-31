import { addDays, format, parseISO, startOfWeek } from 'date-fns'
import type { Habit } from './api'
import { timesOf } from './times'

export const iso = (d: Date) => format(d, 'yyyy-MM-dd')
export const monday = (d: Date) => startOfWeek(d, { weekStartsOn: 1 })

/** The first day asked for: this week's, whose days can be ticked. The weeks before come counted (`earlier`). */
export const firstDay = (today: Date) => iso(monday(today))

/** Past this many weeks, a bar is a month: a phone has no room for more. */
const MOST_WEEKS = 52

export interface Stretch {
  /** Its first Monday. */
  from: string
  /** Days done, one with several times counting for its share while only some are ticked. */
  done: number
  /** Days aimed for. */
  aim: number
  /** How near the aim it came, from 0 to 1. A busy week in a month doesn't make up for an empty one. */
  full: number
}

/** The days done in each week, by its Monday. */
export function doneByWeek(h: Habit): Record<string, number> {
  const weeks = { ...h.earlier }
  const add = (day: string, much: number) => {
    const week = iso(monday(parseISO(day)))
    weeks[week] = (weeks[week] ?? 0) + much
  }
  const times = timesOf(h).length
  for (const day of h.days) add(day, 1)
  for (const [day, some] of Object.entries(h.parts ?? {})) add(day, some.length / times)
  return weeks
}

/** A habit from the week it was started to this one: a stretch for each week, or each month once there are many. */
export function wholeTime(h: Habit, today: string): { by: 'week' | 'month'; stretches: Stretch[] } {
  const done = doneByWeek(h)
  const weeks: Stretch[] = []
  for (let d = monday(parseISO(h.started)); iso(d) <= today; d = addDays(d, 7)) {
    const from = iso(d)
    const n = done[from] ?? 0
    weeks.push({ from, done: n, aim: h.per_week, full: Math.min(1, n / h.per_week) })
  }
  if (weeks.length <= MOST_WEEKS) return { by: 'week', stretches: weeks }

  const months = new Map<string, Stretch[]>()
  for (const w of weeks) {
    const month = w.from.slice(0, 7)
    months.set(month, [...(months.get(month) ?? []), w])
  }
  const sum = (of: Stretch[], what: 'done' | 'aim' | 'full') => of.reduce((n, w) => n + w[what], 0)
  return {
    by: 'month',
    stretches: [...months.values()].map((of) => ({
      from: of[0].from,
      done: sum(of, 'done'),
      aim: sum(of, 'aim'),
      full: sum(of, 'full') / of.length,
    })),
  }
}
