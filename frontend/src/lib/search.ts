import { onlineManager, type QueryClient, type QueryKey } from '@tanstack/react-query'
import { createContext, useContext, useEffect } from 'react'
import { useSearchParams } from 'react-router-dom'
import { hasDriveLink } from './driveLinks'
import { useLatest } from './useLatest'

/** Opens the search, starting from a page: what that page holds comes first in it. */
export const SearchContext = createContext<(from: string) => void>(() => {})
export const useOpenSearch = () => useContext(SearchContext)

const plain = (text: string) => text.normalize('NFD').replace(/\p{M}/gu, '').replace(/’/g, "'").toLowerCase()

/** Whether these texts say every word of a search between them, whatever the case or accents. A search for nothing
 * finds everything. */
export function says(q: string, ...texts: (string | null | undefined)[]): boolean {
  const all = plain(texts.filter(Boolean).join(' '))
  return plain(q)
    .split(/\s+/)
    .every((word) => all.includes(word))
}

/** What a page already loads, for searching it on the device: fetched when it's old, and as it was kept with no
 * connection. */
export async function loaded<T>(qc: QueryClient, queryKey: QueryKey, queryFn: () => Promise<T>): Promise<T> {
  const kept = qc.getQueryData<T>(queryKey)
  if (kept !== undefined && !onlineManager.isOnline()) return kept
  try {
    return await qc.fetchQuery({ queryKey, queryFn, staleTime: 30_000 })
  } catch (e) {
    if (kept !== undefined) return kept
    throw e
  }
}

/** Whether a search is narrowed by an operator (`tag:`, `#bills`, `is:pinned`), which only notes understand. */
export const forNotesOnly = (q: string) => /(^|\s)-?(#|[a-z]+:)\S/i.test(q) && !hasDriveLink(q)

/**
 * For a page whose address can ask for one thing on it (`/plants?plant=…`), as search does: calls `open` with it once
 * the page is `ready`, and takes it out of the address so that asking again works.
 */
export function useAsked(name: string, ready: boolean, open: (id: string) => void) {
  const [params, setParams] = useSearchParams()
  const asked = params.get(name)
  const latest = useLatest(open)
  useEffect(() => {
    if (!asked || !ready) return
    latest.current(asked)
    setParams((p) => (p.delete(name), p), { replace: true })
  }, [asked, ready, name, setParams, latest])
}
