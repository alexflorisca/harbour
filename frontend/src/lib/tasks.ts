import { differenceInCalendarDays, format, parseISO } from 'date-fns'
import type { Task } from '../api'

/** Days from today to a YYYY-MM-DD date: negative when overdue. */
export const daysUntil = (due: string) => differenceInCalendarDays(parseISO(due), new Date())

/** Whether two names are the same list. */
export const sameName = (a: string, b: string) => a.toLowerCase() === b.toLowerCase()

/** "Today", "Tomorrow", "Fri", "14 Dec" or "14 Dec 2027": as short as is still clear. */
export function dueLabel(due: string): string {
  const days = daysUntil(due)
  const d = parseISO(due)
  if (days === 0) return 'Today'
  if (days === 1) return 'Tomorrow'
  if (days === -1) return 'Yesterday'
  if (days > 1 && days < 7) return format(d, 'EEE')
  return format(d, d.getFullYear() === new Date().getFullYear() ? 'd MMM' : 'd MMM yyyy')
}

/** "14 October", or "October 2025" for another year. */
export const sinceLabel = (day: string) =>
  format(parseISO(day), parseISO(day).getFullYear() === new Date().getFullYear() ? 'd MMMM' : 'MMMM yyyy')

/** When a task is for: "Today, 15:00", or only the day when it has no time. */
export const whenLabel = (t: { due: string | null; time?: string | null }) =>
  t.due ? [dueLabel(t.due), t.time].filter(Boolean).join(', ') : ''

const UNIT_NAMES: Record<string, string> = { d: 'day', w: 'week', m: 'month', y: 'year' }
const ONE: Record<string, string> = { '1d': 'Daily', '1w': 'Weekly', '2w': 'Fortnightly', '1m': 'Monthly', '1y': 'Yearly', wd: 'Weekdays' }

/** "Weekly", "Weekdays", "Every 3 months". */
export function repeatLabel(repeat: string): string {
  if (ONE[repeat]) return ONE[repeat]
  return `Every ${parseInt(repeat)} ${UNIT_NAMES[repeat.slice(-1)]}s`
}

/** The repeats offered when changing one on a task. */
export const REPEAT_CHOICES = ['1d', 'wd', '1w', '2w', '1m', '3m', '1y']

const OPERATOR = /(^|\s)-?(?:[a-z]+:"[^"]*"|[a-z]+:\S*|#\S*)/gi

/** Whether a search asks for tasks only, with `type:task`. */
export const tasksOnly = (q: string) => /(^|\s)(?:type|kind):tasks?\b/i.test(q)

/**
 * Tasks whose text has every word of the search (filters like `tag:` aside), best first: the whole text, then
 * text starting with the search, then words starting with it, then the rest.
 */
export function matchTasks<T extends { text: string }>(tasks: T[], q: string, limit = 5): T[] {
  const words = q.replace(OPERATOR, ' ').toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return tasksOnly(q) ? tasks.slice(0, limit) : []
  const phrase = words.join(' ')
  const score = (text: string) => {
    const t = text.toLowerCase().replace(/\s+/g, ' ').trim()
    if (!words.every((w) => t.includes(w))) return -1
    if (t === phrase) return 4
    if (t.startsWith(phrase)) return 3
    const starts = t.split(/[^\p{L}\p{N}]+/u)
    return words.every((w) => starts.some((s) => s.startsWith(w))) ? 2 : 1
  }
  return tasks
    .map((t) => ({ t, s: score(t.text) }))
    .filter((x) => x.s >= 0)
    .sort((a, b) => b.s - a.s || a.t.text.length - b.t.text.length)
    .slice(0, limit)
    .map((x) => x.t)
}

/** Steps read in the order they were added, except where a date or a priority says otherwise. */
const stepOrder = (a: Task, b: Task) => (a.due || b.due || a.priority !== b.priority ? 0 : a.created_at.localeCompare(b.created_at))

/** The open steps of a task. */
export const subtasksOf = (id: string, open: Task[] = []) => open.filter((t) => t.parent_id === id).sort(stepOrder)
