import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useReach } from '@/lib/reach'
import { api } from './api'
import { KEY } from './archive'

/** After an answer, before asking again: an inbox that couldn't be read again would otherwise be asked for without a pause. */
const PAUSE_MS = 500
/** After no answer. */
const TROUBLE_MS = 5_000

const wait = (ms: number, signal: AbortSignal) =>
  new Promise<void>((done) => {
    const timer = setTimeout(done, ms)
    signal.addEventListener('abort', () => (clearTimeout(timer), done()), { once: true })
  })

/** Asks to be told when the inbox is another than `version`, and reads it again when it is. Harbour holds the question for some
 * seconds before saying that nothing has changed, and looks for new mail more often while it does. */
export async function follow(qc: QueryClient, version: string, signal: AbortSignal) {
  while (!signal.aborted) {
    try {
      const now = await api.changed(version, signal)
      if (signal.aborted) return
      if (now.version !== version) await qc.invalidateQueries({ queryKey: KEY, exact: true })
      await wait(PAUSE_MS, signal)
    } catch {
      await wait(TROUBLE_MS, signal)
    }
  }
}

/** Keeps the page up with the inbox while someone is looking at it. */
export function useArrivals(version: string | undefined) {
  const qc = useQueryClient()
  const reached = useReach() === 'ok'
  useEffect(() => {
    if (!version || !reached) return
    let asking: AbortController | undefined
    const looked = () => {
      asking?.abort()
      asking = undefined
      if (document.visibilityState !== 'visible') return
      asking = new AbortController()
      void follow(qc, version, asking.signal)
    }
    looked()
    document.addEventListener('visibilitychange', looked)
    return () => {
      document.removeEventListener('visibilitychange', looked)
      asking?.abort()
    }
  }, [qc, version, reached])
}
