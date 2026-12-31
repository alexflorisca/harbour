import { api } from './harbour'
import type { Task, TaskList } from './types'
import { things } from './words'

/** The one shopping list, whatever it is called. */
export const shoppingList = (lists: TaskList[]) => lists.find((l) => l.shopping)?.name ?? 'Shopping'

/** Puts things on the shopping list, one after another so they stay in order, and says what came of it. */
export async function addToBuy(text: string, lists: TaskList[]): Promise<string> {
  const list = shoppingList(lists)
  const added: Task[] = []
  for (const thing of things(text)) added.push(await api.addTask({ text: thing, list }))
  const already = added.filter((t) => t.already && !t.added_to)
  if (added.length && already.length === added.length) return `Already on the list: ${already.map((t) => t.text).join(', ')}`
  return added.length ? `On the list: ${added.map((t) => t.text).join(', ')}` : ''
}
