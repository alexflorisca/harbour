import { format } from 'date-fns'
import { useEffect, useRef, useSyncExternalStore } from 'react'

/**
 * Today's date (yyyy-MM-dd), and a re-render when it changes. The apps stay open for days, and a page that worked
 * out "today" when it last rendered would otherwise keep showing yesterday's: ticking yesterday's habit, greeting
 * the evening in the morning. The day is checked at midnight and whenever the app comes back into view, as a
 * phone's timers sleep while it is put away.
 */
export function useToday(): string {
  return useSyncExternalStore(subscribe, todayKey)
}

const todayKey = () => format(new Date(), 'yyyy-MM-dd')

const listeners = new Set<() => void>()
let shown = todayKey()
let timer: ReturnType<typeof setTimeout> | undefined

function check() {
  const now = todayKey()
  if (now !== shown) {
    shown = now
    listeners.forEach((l) => l())
  }
  schedule()
}

function schedule() {
  clearTimeout(timer)
  const now = new Date()
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 0, 0, 1)
  timer = setTimeout(check, midnight.getTime() - now.getTime())
}

function onVisible() {
  if (document.visibilityState === 'visible') check()
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  if (listeners.size === 1) {
    shown = todayKey()
    schedule()
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener('focus', check)
  }
  return () => {
    listeners.delete(listener)
    if (!listeners.size) {
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener('focus', check)
    }
  }
}

/** When the day changes, everything that depends on it is asked for again: today's tasks, events, brief. */
export function useRefreshOnNewDay(refresh: () => void) {
  const today = useToday()
  const seen = useRef(today)
  const latest = useRef(refresh)
  useEffect(() => {
    latest.current = refresh
  })
  useEffect(() => {
    if (seen.current !== today) {
      seen.current = today
      latest.current()
    }
  }, [today])
}
