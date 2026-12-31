import { useSyncExternalStore } from 'react'
import { api, type PageTasks } from '../api'

/** What was found to do on a page just added. Kept while the app is open: an offer, not something to come back to for weeks. */
export interface Found extends PageTasks {
  at: number
}

const found = new Map<string, Found>()
const listeners = new Set<() => void>()
const changed = () => listeners.forEach((l) => l())

/** Looks for things to do on a page just added, behind its note. `scanned` means it came from the document scanner. */
export async function lookForThingsToDo(id: string, scanned: boolean) {
  try {
    const page = await api.thingsToDo(id, scanned)
    if (page.kind === 'none' || !page.actions.length) return
    found.set(id, { ...page, at: Date.now() })
    changed()
  } catch {
    // An extra on top of the upload, which has already worked.
  }
}

export function forgetThingsToDo(id: string) {
  if (found.delete(id)) changed()
}

export const useThingsToDo = (id: string): Found | undefined =>
  useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => found.get(id),
  )
