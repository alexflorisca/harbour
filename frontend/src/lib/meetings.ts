import type { CalendarEvent, Meeting } from '../api'

const START = 'harbour:meeting'

export interface StartMeeting {
  /** The event in the calendar, or null for a meeting that isn't in it. */
  event: CalendarEvent | null
  /** Record at once, rather than asking for its name and what to record first. */
  now: boolean
  /** Nobody pressed anything: it was planned, and has started. */
  byItself?: boolean
}

/** Opens the meeting recorder, for an event in the calendar or for a meeting that isn't in it. */
export function startMeeting(event: CalendarEvent | null = null, now = false) {
  window.dispatchEvent(new CustomEvent<StartMeeting>(START, { detail: { event, now } }))
}

export function onStartMeeting(fn: (start: StartMeeting) => void): () => void {
  const listener = (e: Event) => fn((e as CustomEvent<StartMeeting>).detail)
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

/** Whether to offer recording a meeting now: from about a minute before it starts until a while after. */
export function offerNow(e: CalendarEvent, now = Date.now()): boolean {
  if (e.all_day || !e.meeting) return false
  const start = Date.parse(e.start)
  const end = Date.parse(e.end)
  return now >= start - OFFER_BEFORE_MS && now < Math.min(end, start + OFFER_UNTIL_MS)
}

// Browsers let a page that's out of sight look at the time only once a minute, so it's offered between a minute and a
// half and half a minute before.
const OFFER_BEFORE_MS = 90_000
const OFFER_UNTIL_MS = 20 * 60_000

/** Whether a press of Transcribe on an event starts recording at once. Before then it plans that for when it starts. */
export const aboutToStart = (e: CalendarEvent, now = Date.now()) => now >= Date.parse(e.start) - 5 * 60_000

/** Whether a planned meeting is to be recorded now. It may have been moved, or recorded, since the Mac app was told of it. */
export const due = (m: Meeting, now = Date.now()) =>
  !!m.planned && !m.recorded && now >= Date.parse(m.start) - 60_000 && now < Date.parse(m.end)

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

/** Whether this is a Mac app that starts recording planned meetings by itself. */
export const startsAlone =
  !!mac && ((window as unknown as { harbourMac?: { meetings?: number } }).harbourMac?.meetings ?? 0) >= 2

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

/** Whether this browser can record a call's sound from another tab or app: Chrome and Edge on a computer can.
 * Safari and the Mac app's web view share a screen without its sound, and phones can't share at all. */
export const canRecordCall =
  !!mac ||
  (typeof navigator !== 'undefined' &&
    !!navigator.mediaDevices?.getDisplayMedia &&
    /Chrome|Edg\//.test(navigator.userAgent) &&
    !/Android|Mobile|RecallMac/.test(navigator.userAgent))
