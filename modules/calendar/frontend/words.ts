import { addDays, differenceInCalendarDays, differenceInMinutes, format, isSameDay, parseISO } from 'date-fns'
import type { CalendarEvent } from '@/api'
import type { EventDetails, When } from './api'
import { dayName, iso } from './dates'
import { saysYear } from '@/lib/year'
import { duration } from './shape'

/** When an event is, in two lines: the hours large, and the day and length under them. */
export function whenWords(e: CalendarEvent, now: Date): { main: string; detail: string } {
  const start = parseISO(e.start)
  const dated = (d: Date, day = 'EEEE') => format(d, `${day} d MMMM${saysYear(d, now) ? ' yyyy' : ''}`)
  const near = Math.abs(differenceInCalendarDays(start, now)) <= 1 && start >= addDays(now, -1)
  const name = near && /^To/.test(dayName(iso(start))) ? `${dayName(iso(start))}, ` : ''
  if (e.all_day) {
    // Google's end is the day after the last.
    const last = addDays(parseISO(e.end), -1)
    const days = differenceInCalendarDays(last, start) + 1
    if (days <= 1) return { main: `${name}${dated(start)}`, detail: 'All day' }
    return { main: `${dated(start, 'EEE')} – ${dated(last, 'EEE')}`, detail: `${days} days` }
  }
  const end = parseISO(e.end)
  const long = differenceInMinutes(end, start)
  if (isSameDay(start, end) || format(end, 'HH:mm') === '00:00')
    return { main: `${format(start, 'HH:mm')} – ${format(end, 'HH:mm')}`, detail: `${name}${dated(start)} · ${duration(long)}` }
  return {
    main: `${format(start, 'EEE d MMM, HH:mm')} – ${format(end, 'EEE d MMM, HH:mm')}`,
    detail: long < 24 * 60 ? duration(long) : `${name}${dated(start)}`,
  }
}

/** "Now", or how long until an event later today: the only times it's worth saying. */
export function soon(e: CalendarEvent, now: Date): string | null {
  if (e.all_day) return null
  const start = parseISO(e.start)
  if (parseISO(e.end) <= now) return null
  if (start <= now) return 'Now'
  const minutes = Math.ceil((start.getTime() - now.getTime()) / 60_000)
  return isSameDay(start, now) ? `In ${duration(minutes)}` : null
}

/** An event's time as its form holds it, on this device's clock. */
export function whenOf(e: CalendarEvent): When {
  const start = parseISO(e.start)
  if (e.all_day) return { day: e.start.slice(0, 10), at: null, last: iso(addDays(parseISO(e.end), -1)) }
  return { day: iso(start), at: format(start, 'HH:mm'), minutes: differenceInMinutes(parseISO(e.end), start) }
}

const CALLS: [RegExp, string][] = [
  [/(^|\.)meet\.google\.com$/, 'Google Meet'],
  [/(^|\.)zoom(gov\.com|\.us)$/, 'Zoom'],
  [/(^|\.)teams\.(microsoft\.com|live\.com|microsoft\.us|cloud\.microsoft)$/, 'Teams'],
  [/(^|\.)webex\.com$/, 'Webex'],
]

/** What a call is on, by its address: null for one that isn't a web address at all. */
export function callName(address: string | null | undefined): string | null {
  try {
    const u = new URL(address ?? '')
    if (!/^https?:$/.test(u.protocol)) return null
    return CALLS.find(([host]) => host.test(u.hostname))?.[1] ?? 'the call'
  } catch {
    return null
  }
}

/** Where tapping a place goes: the page it is, or the map. */
export const placeLink = (location: string) =>
  /^https?:\/\/\S+$/i.test(location.trim())
    ? location.trim()
    : `https://www.google.com/maps/search/?${new URLSearchParams({ api: '1', query: location.replace(/\s*\n\s*/g, ', ') })}`

/** A web address short enough to read: its site, and the start of the page. */
export function shortAddress(text: string): string {
  if (!/^https?:\/\/\S+$/i.test(text)) return text
  const bare = text.replace(/^https?:\/\/(www\.)?/i, '').replace(/\/$/, '')
  return bare.length > 42 ? `${bare.slice(0, 40)}…` : bare
}

/** An event's notes as they are edited: plain text, with the address after a link that is said in words. */
export const notesText = (notes: EventDetails['notes']) =>
  notes.map((p) => (p.href && p.href !== p.text ? `${p.text} (${p.href})` : p.text)).join('')

const ANSWERED = [
  ['yes', 'Going'],
  ['maybe', 'Maybe'],
  [null, 'No answer yet'],
  ['no', 'Can’t come'],
] as const

/** The people invited, by what they said, leaving out answers nobody gave. */
export const answered = (people: EventDetails['people']) =>
  ANSWERED.map(([answer, label]) => ({ label, people: people.filter((p) => p.answer === answer) })).filter(
    (g) => g.people.length,
  )

/** What a link in one of Google Calendar's own emails asks for: an answer to the invitation, or to open the event. */
export function googleAsks(href: string): 'yes' | 'maybe' | 'no' | 'open' | null {
  let u: URL
  try {
    u = new URL(href)
  } catch {
    return null
  }
  if (
    u.protocol !== 'https:' ||
    !(u.hostname === 'calendar.google.com' || (u.hostname === 'www.google.com' && u.pathname.startsWith('/calendar/')))
  )
    return null
  const action = u.searchParams.get('action')
  if (action === 'VIEW') return 'open'
  return action === 'RESPOND' ? (({ 1: 'yes', 2: 'no', 3: 'maybe' } as const)[u.searchParams.get('rst') ?? ''] ?? null) : null
}
