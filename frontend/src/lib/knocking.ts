import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { check } from '../api/client'
import { useReach } from './reach'

/** The waits between knocks while the server isn't answering: quick at first, as it is usually back in a moment. The last one repeats. */
const WAITS_MS = [500, 1_000, 1_000, 2_000, 2_000, 5_000]

/**
 * Looks out for Harbour while it can't be reached, at once when the app is come back to. When it answers, whatever
 * failed to load is asked for again.
 */
export function useKnocking() {
  const reach = useReach()
  const qc = useQueryClient()

  useEffect(() => {
    if (reach !== 'unreachable') return
    let stopped = false
    let tries = 0
    let next: ReturnType<typeof setTimeout> | undefined
    const wait = () => {
      clearTimeout(next)
      if (!stopped && document.visibilityState === 'visible') next = setTimeout(knock, WAITS_MS[Math.min(tries++, WAITS_MS.length - 1)])
    }
    const knock = () => void check().then(wait)
    const looked = () => {
      tries = 0
      wait()
    }
    wait()
    document.addEventListener('visibilitychange', looked)
    return () => {
      stopped = true
      clearTimeout(next)
      document.removeEventListener('visibilitychange', looked)
    }
  }, [reach])

  useEffect(() => {
    if (reach === 'ok') void qc.refetchQueries({ type: 'active', predicate: (q) => q.state.status === 'error' })
  }, [reach, qc])
}
