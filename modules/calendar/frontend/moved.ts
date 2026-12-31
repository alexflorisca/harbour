import { useEffect } from 'react'
import { useLatest } from '@/lib/useLatest'

// An event is open over whatever page it was tapped on, so the calendar beneath has to be told where it went.

const listeners = new Set<(day: string) => void>()

/** Says that an event is now on this day. */
export const saidMoved = (day: string) => listeners.forEach((l) => l(day))

export function useMoved(onMoved: (day: string) => void) {
  const latest = useLatest(onMoved)
  useEffect(() => {
    const hear = (day: string) => latest.current(day)
    listeners.add(hear)
    return () => void listeners.delete(hear)
  }, [latest])
}
