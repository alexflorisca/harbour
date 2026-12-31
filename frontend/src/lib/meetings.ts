import type { CalendarEvent } from '../api'

const START = 'harbour:meeting'

/** Opens the meeting recorder, for an event in the calendar or for a meeting that isn't in it. */
export function startMeeting(event?: CalendarEvent | null) {
  window.dispatchEvent(new CustomEvent(START, { detail: event ?? null }))
}

export function onStartMeeting(fn: (event: CalendarEvent | null) => void): () => void {
  const listener = (e: Event) => fn((e as CustomEvent<CalendarEvent | null>).detail)
  window.addEventListener(START, listener)
  return () => window.removeEventListener(START, listener)
}

/** The key a meeting is remembered by: a repeating meeting's occurrences share an id but not a start. */
export const meetingKey = (e: CalendarEvent) => `${e.id}@${e.start}`

const DISMISSED = 'meetings-dismissed'

export function dismissed(): string[] {
  try {
    return JSON.parse(localStorage.getItem(DISMISSED) ?? '[]') as string[]
  } catch {
    return []
  }
}

export function dismiss(e: CalendarEvent) {
  dismissKey(meetingKey(e))
}

/** Not to be offered again, by the key `meetingKey` gives. */
export function dismissKey(key: string) {
  // Only the last few are worth keeping: older meetings are long over.
  localStorage.setItem(DISMISSED, JSON.stringify([...dismissed().filter((k) => k !== key), key].slice(-50)))
}

/** Whether to offer recording a meeting now: from a few minutes before it starts until a while after. */
export function offerNow(e: CalendarEvent, now = Date.now()): boolean {
  if (e.all_day || !e.meeting) return false
  const start = Date.parse(e.start)
  const end = Date.parse(e.end)
  return now >= start - OFFER_BEFORE_MS && now < Math.min(end, start + OFFER_UNTIL_MS)
}

const OFFER_BEFORE_MS = 3 * 60_000
const OFFER_UNTIL_MS = 20 * 60_000

interface MacBridge {
  postMessage: (message: Record<string, unknown>) => void
}

/** The Mac app's own side, when the page runs in a Mac app new enough to have it: Mac notifications for meetings, and
 * recording a call's sound, which its web view can't. */
export const mac: MacBridge | null = (() => {
  if (typeof window === 'undefined') return null
  const w = window as unknown as {
    harbourMac?: { meetings?: number }
    webkit?: { messageHandlers?: { recall?: MacBridge } }
  }
  const handler = w.webkit?.messageHandlers?.recall
  return w.harbourMac?.meetings && handler ? handler : null
})()

/** Waits for the Mac app's answer about the call's sound for one note. */
export function macCall(item: string, want: (state: string) => boolean, timeoutMs: number): Promise<MacCallEvent> {
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => {
      window.removeEventListener('harbour:call', listener)
      reject(new Error('The Mac app didn’t answer.'))
    }, timeoutMs)
    const listener = (e: Event) => {
      const d = (e as CustomEvent<MacCallEvent>).detail
      if (d.item !== item || !(want(d.state) || d.state === 'error')) return
      clearTimeout(timer)
      window.removeEventListener('harbour:call', listener)
      if (d.state === 'error') reject(new Error(d.message ?? 'The call’s sound couldn’t be recorded.'))
      else resolve(d)
    }
    window.addEventListener('harbour:call', listener)
  })
}

interface MacCallEvent {
  state: 'started' | 'uploaded' | 'error'
  item: string
  message?: string
  /** When the call's sound started, in milliseconds since 1970. */
  startedAt?: number
}

/** How long before a meeting its notification comes. */
export const NOTIFY_BEFORE_MS = 3 * 60_000

/** Whether this browser can record a call's sound from another tab or app: Chrome and Edge on a computer can.
 * Safari and the Mac app's web view share a screen without its sound, and phones can't share at all. */
export const canRecordCall =
  !!mac ||
  (typeof navigator !== 'undefined' &&
    !!navigator.mediaDevices?.getDisplayMedia &&
    /Chrome|Edg\//.test(navigator.userAgent) &&
    !/Android|Mobile|RecallMac/.test(navigator.userAgent))
