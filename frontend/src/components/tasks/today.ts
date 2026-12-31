import type { Task } from '../../api'
import { plural } from '../../lib/format'
import { doneToday, SHOP_DONE } from '../../lib/shop'
import { daysUntil } from '../../lib/tasks'

export interface TodayTask {
  key: string
  done: boolean
  /** The food shop, however much was bought. */
  shop?: boolean
}

/** More gulls than this and they are too small to tell apart. */
export const MOST = 10

/**
 * Today's tasks: those due by today and still open, and those done today. They keep the order they were added in,
 * so one that is ticked keeps its place. A repeating task leaves a done copy with the same time of adding. A food shop is
 * one thing done, after the rest, whatever was ticked off `shoppingList`.
 */
export function todaysTasks(open: Task[], done: Task[], shoppingList: string): TodayTask[] {
  const due = open.filter((t) => !t.parent_id && !t.waiting && t.due && daysUntil(t.due) <= 0)
  const { tasks, shop } = doneToday(done, shoppingList)
  const today: TodayTask[] = [...due, ...tasks.filter((t) => !t.parent_id)]
    .sort((a, b) => a.created_at.localeCompare(b.created_at) || a.text.localeCompare(b.text))
    .map((t) => ({ key: `${t.created_at} ${t.text}`, done: t.done }))
  return shop ? [...today, { key: 'shop', done: true, shop }] : today
}

/** What fits on the rail. Past `MOST` it keeps the share that is done, so a long day still empties as it goes. */
export function onRail(all: TodayTask[]): TodayTask[] {
  if (all.length <= MOST) return all
  const done = Math.floor((all.filter((t) => t.done).length / all.length) * MOST)
  return Array.from({ length: MOST }, (_, i) => ({ key: String(i), done: i < done }))
}

/** "4 left for today, 2 done. Food shop done.": the picture in words. */
export function todayLine(all: TodayTask[]): string {
  const tasks = all.filter((t) => !t.shop)
  if (tasks.length === all.length) return tasksLine(tasks)
  return tasks.length ? `${tasksLine(tasks)} ${SHOP_DONE}` : SHOP_DONE
}

function tasksLine(all: TodayTask[]): string {
  if (!all.length) return 'Nothing for today.'
  const done = all.filter((t) => t.done).length
  const left = all.length - done
  if (!left) return 'That’s everything for today.'
  return done ? `${left} left for today, ${done} done.` : `${plural(left, 'task')} for today.`
}
