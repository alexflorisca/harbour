import type { Task, TaskList } from '../api'
import { daysUntil, sameName } from './tasks'

/** This many things bought in a day are a shop. Fewer are something picked up on the way. */
const A_SHOP = 5

export const SHOP_DONE = 'Food shop done.'

/** What the shopping list is called, whatever people had it as. */
export const shoppingName = (lists?: TaskList[]) => lists?.find((l) => l.shopping)?.name ?? 'Shopping'

/** What was done today, apart from what was bought: that isn't so many things done, but one shop when there's enough of it.
 * Something on the shopping list with a day of its own is a task like any other. */
export function doneToday(done: Task[], shoppingList: string): { tasks: Task[]; shop: boolean } {
  const today = done.filter((t) => t.done_at && daysUntil(t.done_at) === 0)
  const bought = today.filter((t) => !t.due && sameName(t.list ?? '', shoppingList))
  return {
    tasks: today.filter((t) => !bought.includes(t)),
    // What was only looked for in the cupboard is under another line, and doesn't make a shop.
    shop: bought.filter((t) => !t.parent_id).length >= A_SHOP,
  }
}
