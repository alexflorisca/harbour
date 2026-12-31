import { addDays, format, parseISO, startOfWeek } from 'date-fns'
import type { Habit } from './api'
import { timesOf } from './times'

export const iso = (d: Date) => format(d, 'yyyy-MM-dd')
export const monday = (d: Date) => startOfWeek(d, { weekStartsOn: 1 })

/** The first day asked for: this week's, whose days can be ticked. The weeks before come counted (`earlier`). */
export const firstDay = (today: Date) => iso(monday(today))

export interface Week {
  /** Its Monday. */
  from: string
  /** Days done, one with several times counting for its share while only some are ticked. */
  done: number
  /** From 0, nothing done, to 4, done as often as aimed for. */
  level: 0 | 1 | 2 | 3 | 4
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

const levelOf = (full: number): Week['level'] => (full <= 0 ? 0 : full >= 1 ? 4 : full > 2 / 3 ? 3 : full > 1 / 3 ? 2 : 1)

/** Every week of a habit, from the one it was started to this one. */
export function weeksOf(h: Habit, today: string): Week[] {
  const done = doneByWeek(h)
  const weeks: Week[] = []
  for (let d = monday(parseISO(h.started)); iso(d) <= today; d = addDays(d, 7)) {
    const from = iso(d)
    const n = done[from] ?? 0
    weeks.push({ from, done: n, level: levelOf(n / h.per_week) })
  }
  return weeks
}
