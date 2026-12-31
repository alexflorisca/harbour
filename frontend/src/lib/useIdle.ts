import { useIsFetching } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

/** False until the first requests have finished and the browser is idle, so background fetches wait for what's
 * on screen. Stays true after that. */
export function useIdle(): boolean {
  const [idle, setIdle] = useState(false)
  const busy = useIsFetching() > 0
  useEffect(() => {
    if (idle || busy) return
    if (typeof requestIdleCallback === 'function') {
      const id = requestIdleCallback(() => setIdle(true), { timeout: 1000 })
      return () => cancelIdleCallback(id)
    }
    const t = setTimeout(() => setIdle(true), 100)
    return () => clearTimeout(t)
  }, [idle, busy])
  return idle
}
