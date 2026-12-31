import { passing } from '@/api/client'
import { onReachChange, reach } from '@/lib/reach'

/** The waits between tries: each twice the last, then every half minute, giving up after about two minutes. That
 * outlasts Harbour restarting and Gmail asking to slow down, which it counts by the minute. */
export const WAITS = [1, 2, 4, 8, 16, 30, 30, 30].map((s) => s * 1000)

/** Lets `ms` pass, or less when Harbour can be reached again before then. */
const pause = (ms: number) =>
  new Promise<void>((resolve) => {
    const done = () => (clearTimeout(timer), stop(), resolve())
    const timer = setTimeout(done, ms)
    const stop = onReachChange(() => reach() === 'ok' && done())
  })

/** Sends something that is safe to send twice, trying again while the failure is one that may pass. Throws the last
 * failure once it's no use. */
export async function persist<T>(send: () => Promise<T>): Promise<T> {
  for (const wait of WAITS) {
    try {
      return await send()
    } catch (e) {
      if (!passing(e)) throw e
      await pause(wait)
    }
  }
  return send()
}
