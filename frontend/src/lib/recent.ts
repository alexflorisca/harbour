import type { Kind } from '../api'

interface RecentItem {
  id: string
  title: string
  kind: Kind
  source?: string
  icon?: string
}

const ITEMS = 'recall.recent-items'
const SEARCHES = 'recall.recent-searches'
const MAX = 8

function read<T>(key: string): T[] {
  try {
    const v = JSON.parse(localStorage.getItem(key) ?? '[]')
    return Array.isArray(v) ? v : []
  } catch {
    return []
  }
}

function push<T>(key: string, value: T, same: (a: T) => boolean) {
  localStorage.setItem(key, JSON.stringify([value, ...read<T>(key).filter((v) => !same(v))].slice(0, MAX)))
}

export const recentItems = () => read<RecentItem>(ITEMS)
export const recentSearches = () => read<string>(SEARCHES)

export function rememberItem(item: RecentItem) {
  push(ITEMS, { id: item.id, title: item.title, kind: item.kind, source: item.source, icon: item.icon }, (v) => v.id === item.id)
}

export function forgetItem(id: string) {
  localStorage.setItem(ITEMS, JSON.stringify(recentItems().filter((v) => v.id !== id)))
}

export function rememberSearch(q: string) {
  const t = q.trim()
  if (t.length > 1) push(SEARCHES, t, (v) => v.toLowerCase() === t.toLowerCase())
}

/** Forgets what was opened and searched on this device, so the next person to sign in doesn't see it. */
export function forgetRecent() {
  localStorage.removeItem(ITEMS)
  localStorage.removeItem(SEARCHES)
}
