import { useCallback, useSyncExternalStore } from 'react'
import type { NotebookKey } from '../module'

/**
 * How a page of many things is laid out: rows (list) or tiles (icons, a grid of cards with pictures).
 * Each kind of page keeps its own choice on this device, so notes can be tiles while notebooks stay a list.
 */
export type Layout = 'list' | 'grid'

/** The pages that can switch. Note lists, the library and Drive folders share 'items'; a module's notebook of photos (recipes) has its own. */
export type LayoutScope = 'items' | 'notebooks' | NotebookKey

const KEY = 'recall.layout'
const listeners = new Set<() => void>()

function read(): Partial<Record<LayoutScope, Layout>> {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? '{}') ?? {}
  } catch {
    return {}
  }
}

let saved = read()

export function setLayout(scope: LayoutScope, layout: Layout) {
  saved = { ...saved, [scope]: layout }
  localStorage.setItem(KEY, JSON.stringify(saved))
  listeners.forEach((l) => l())
}

/** The layout chosen for a kind of page, and a setter. `fallback` is used until one is chosen. */
export function useLayout(scope: LayoutScope, fallback: Layout = 'list'): [Layout, (l: Layout) => void] {
  const layout = useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => saved[scope] ?? fallback,
  )
  return [layout, useCallback((l: Layout) => setLayout(scope, l), [scope])]
}

// Another tab's choice applies here too.
window.addEventListener('storage', (e) => {
  if (e.key !== KEY) return
  saved = read()
  listeners.forEach((l) => l())
})
