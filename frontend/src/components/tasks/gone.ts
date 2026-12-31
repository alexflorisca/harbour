import { useSyncExternalStore } from 'react'
import type { Task } from '../../api'

/**
 * Tasks just ticked (or unticked, in Completed). They leave the page at the tap, before the server has answered: a row
 * that went a moment later would move the next one from under the finger. A repeating task is gone as the one for that
 * day, so it shows again with its next date.
 */
const keyOf = (t: Task) => `${t.id} ${t.done} ${t.due}`

/** Whether each has been saved by now. */
let gone: ReadonlyMap<string, boolean> = new Map()
const listeners = new Set<() => void>()

function set(change: (next: Map<string, boolean>) => void) {
  const next = new Map(gone)
  change(next)
  gone = next
  listeners.forEach((tell) => tell())
}

export const leave = (t: Task) =>
  set((g) => {
    g.set(keyOf(t), false)
    // Unticked again, it is no longer gone from where it was ticked.
    g.delete(keyOf({ ...t, done: !t.done }))
  })
export const saved = (t: Task) => gone.has(keyOf(t)) && set((g) => g.set(keyOf(t), true))
export const comeBack = (t: Task) => gone.has(keyOf(t)) && set((g) => g.delete(keyOf(t)))

/** Forgets the ones a fresh list no longer has, so that one opened again elsewhere shows. */
export function settle(list: Task[]) {
  const there = new Set(list.map(keyOf))
  const done = [...gone].filter(([key, isSaved]) => isSaved && !there.has(key))
  if (done.length) set((g) => done.forEach(([key]) => g.delete(key)))
}

/** Whether a task has gone, by itself or along with the one it is under. */
export function useGone() {
  const now = useSyncExternalStore(
    (tell) => {
      listeners.add(tell)
      return () => listeners.delete(tell)
    },
    () => gone,
  )
  const isGone = (t: Task) => now.has(keyOf(t))
  return {
    isGone,
    without: (list: Task[]) => {
      if (!now.size) return list
      const ids = new Set(list.filter(isGone).map((t) => t.id))
      return ids.size ? list.filter((t) => !ids.has(t.id) && !(t.parent_id && ids.has(t.parent_id))) : list
    },
  }
}
