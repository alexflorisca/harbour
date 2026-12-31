import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'

/** When background work finishes, lists and items may have new titles, tags and notebooks. During a long import
 *  the count drops on most polls, so this refreshes at most every 15 s, with one more after the last drop. */
export function useRefreshAsJobsFinish(pending: number) {
  const qc = useQueryClient()
  const prevPending = useRef(pending)
  const lastRefresh = useRef(0)
  const trailing = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => {
    const refresh = () => {
      clearTimeout(trailing.current)
      trailing.current = undefined
      lastRefresh.current = Date.now()
      qc.invalidateQueries({ queryKey: ['items'] })
      // The items themselves, not their related items or suggestions, which are slow and rarely change.
      qc.invalidateQueries({ queryKey: ['item'], predicate: (q) => q.queryKey.length === 2 })
      qc.invalidateQueries({ queryKey: ['notebooks'] })
      qc.invalidateQueries({ queryKey: ['tags'] })
    }
    if (prevPending.current > 0 && pending < prevPending.current) {
      const wait = lastRefresh.current + 15_000 - Date.now()
      if (pending === 0 || wait <= 0) refresh()
      else trailing.current ??= setTimeout(refresh, wait)
    }
    prevPending.current = pending
  }, [pending, qc])
  useEffect(() => () => clearTimeout(trailing.current), [])
}
