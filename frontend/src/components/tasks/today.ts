import type { Task } from '../../api'
import { plural } from '../../lib/format'
import { daysUntil } from '../../lib/tasks'

export interface TodayTask {
  key: string
  done: boolean
}

/** More gulls than this and they are too small to tell apart. */
export const MOST = 10

/**
 * Today's tasks: those due by today and still open, and those done today. They keep the order they were added in,
 * so one that is ticked keeps its place. A repeating task leaves a done copy with the same time of adding.
 */
export function todaysTasks(open: Task[], done: Task[]): TodayTask[] {
  const due = open.filter((t) => !t.parent_id && !t.waiting && t.due && daysUntil(t.due) <= 0)
  const finished = done.filter((t) => !t.parent_id && t.done_at && daysUntil(t.done_at) === 0)
  return [...due, ...finished]
    .sort((a, b) => a.created_at.localeCompare(b.created_at) || a.text.localeCompare(b.text))
    .map((t) => ({ key: `${t.created_at} ${t.text}`, done: t.done }))
}

/** What fits on the rail. Past `MOST` it keeps the share that is done, so a long day still empties as it goes. */
export function onRail(all: TodayTask[]): TodayTask[] {
  if (all.length <= MOST) return all
  const done = Math.floor((all.filter((t) => t.done).length / all.length) * MOST)
  return Array.from({ length: MOST }, (_, i) => ({ key: String(i), done: i < done }))
}

/** "4 left for today, 2 done": the picture in words. */
export function todayLine(all: TodayTask[]): string {
  if (!all.length) return 'Nothing for today.'
  const done = all.filter((t) => t.done).length
  const left = all.length - done
  if (!left) return 'That’s everything for today.'
  return done ? `${left} left for today, ${done} done.` : `${plural(left, 'task')} for today.`
}
