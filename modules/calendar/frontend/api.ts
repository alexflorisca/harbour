import { type CalendarEvent, type Item, json, type ListItem, query, request, type Task, type TaskNeeds } from '@/api'
import { sendOrKeep } from '@/offline/outbox'

export type Part = 'day' | 'evening'

export interface Day {
  day: string
  events: CalendarEvent[]
  tasks: (Pick<Task, 'id' | 'text' | 'mentions'> & { time?: string | null })[]
  reminders: { id: string; text: string; item_id: string }[]
  /** Time kept clear on this day. */
  clear: Part[]
  /** Trips this day is part of. Missing from days kept on the device before there were any. */
  trips?: Trip[]
}

/** Days away, found from bookings or added. `last` is the last day. */
export interface Trip {
  id: string
  title: string
  first: string
  last: string
}

export interface TripEntry {
  key: string
  kind: 'flight' | 'train' | 'stay' | 'car' | 'table' | 'tickets' | 'event'
  title: string
  /** A flight's number. */
  number: string | null
  /** The booking's reference. */
  ref: string | null
  /** The item of the email that confirmed it. */
  email: string | null
  /** That email itself. Missing from trips kept on the device before there was one. */
  email_link?: string | null
  files: { message_id: string; part_id: string; filename: string }[]
  event: CalendarEvent
}

export type TripNote = Pick<Item, 'id' | 'title' | 'icon' | 'kind' | 'source'> & { preview: string }

export interface TripPage extends Trip {
  connected: boolean
  error?: string
  /** With `error`: what the calendar last had shows. */
  kept?: boolean
  days: { day: string; entries: TripEntry[] }[]
  /** What someone said isn't part of the trip. */
  left_out: TripEntry[]
  notes: TripNote[]
  /** The person's notes that name the place and aren't with the trip. */
  mentions: TripNote[]
}

export interface Days {
  /** Which calendar they were made from (see `catchUp`). Missing from days kept on the device before there was one. */
  version?: string
  /** Whether Google Calendar is connected; without it only tasks and reminders show. */
  connected: boolean
  /** Set when Google couldn't be reached. */
  error?: string
  /** With `error`: the events are what the calendar last had, rather than missing. */
  kept?: boolean
  days: Day[]
}

export type Answer = 'yes' | 'maybe' | 'no'
/** Which of a repeating event's times a change is for. */
export type Scope = 'this' | 'following' | 'all'
export type Repeat = 'never' | 'daily' | 'weekdays' | 'weekly' | 'fortnightly' | 'monthly' | 'yearly'

/** An event opened: what the days have, and the rest of what it says. */
export interface EventDetails extends CalendarEvent {
  people: { name: string; email: string; answer: Answer | null }[]
  invited_by: string | null
  /** The person's own answer to an invitation; null for an event of their own. */
  my_answer: Answer | 'none' | null
  /** Its description as text to show one piece after another, some of it links. */
  notes: { text: string; href?: string }[]
  files: { title: string; link: string }[]
  /** Which calendar it is in, when there are several. */
  calendar: string | null
  /** The meeting note made from it. */
  note: { id: string; title: string } | null
  /** The email or note it was made from. */
  source?: Source | null
  /** What else in Harbour goes with it, a few of each. Null when that couldn't be found. */
  related?: {
    /** People its title names who aren't guests. */
    named: { id: string; name: string }[]
    tasks: Task[]
    notes: ListItem[]
    /** Whose email goes with it, and how many of them a conversation must be between. */
    mail: { addresses: string[]; between: number } | null
    /** From an organisation its title names, around the time it is at. */
    organisations?: TaskNeeds['organisations']
    emails?: TaskNeeds['emails']
    files?: TaskNeeds['files']
  } | null
}

/** An email, by its address in Gmail, or a page in Harbour. */
export interface Source {
  title: string
  link: string
}

/** An invitation in an email. */
export interface EmailInvitation {
  /** `cancelled`: the email says it's off. `gone`: it isn't in the calendar any more. `off`: the calendar of the
   *  account the email is in isn't connected, and nothing else is known. */
  state: 'open' | 'cancelled' | 'gone' | 'off'
  /** As the calendar has it now. Its id is empty when it isn't there yet. */
  event?: CalendarEvent
  my_answer?: Answer | 'none' | null
  my_note?: string
  invited_by?: string | null
  /** The account has no calendar here: an answer is sent, and the event isn't put anywhere. */
  email_only?: boolean
  /** It has moved since the email was sent. */
  moved?: boolean
}

/** When an event is: `at` and `minutes`, or all day until `last`. */
export interface When {
  day: string
  /** "HH:MM", or null for all day. */
  at: string | null
  minutes?: number
  last?: string
}

export interface EventFields extends Partial<When> {
  title?: string
  location?: string
  notes?: string
  guests?: string[]
  /** Who was invited before the change, so anyone added elsewhere since stays. */
  guests_were?: string[]
  repeat?: Repeat
  /** The last day it may repeat on. */
  until?: string | null
  /** Give it a Google Meet call, or take that away. */
  meet?: boolean
}

type Key = Pick<CalendarEvent, 'id' | 'account_id'>
const at = (e: Key, more = {}) => query({ id: e.id, account: e.account_id || undefined, ...more })
/** Times are said as they read on this device's clock. */
const zoned = (f: EventFields) => (f.day ? { ...f, zone: Intl.DateTimeFormat().resolvedOptions().timeZone } : f)

/** An event a search found. */
export interface FoundEvent {
  id: string
  title: string
  date: string
  link: string
}

export const api = {
  search: (q: string, limit: number) => request<FoundEvent[]>(`/api/calendar/search${query({ q, limit })}`),
  days: (start: string, days: number) => request<Days>(`/api/calendar/days${query({ start, days })}`),
  version: () => request<{ version: string }>('/api/calendar/version'),
  event: (e: Key) => request<EventDetails>(`/api/calendar/event${at(e)}`),
  repeat: (e: Key) => request<{ repeat: Repeat | 'custom'; until: string | null }>(`/api/calendar/event/repeat${at(e)}`),
  /** `account` is which Google account's calendar, when there are several. */
  addEvent: (f: EventFields, tell: boolean, source?: Source, account?: string) =>
    request<CalendarEvent>('/api/calendar/events', json('POST', { ...zoned(f), tell, source, account })),
  editEvent: (e: Key, f: EventFields, scope: Scope, tell: boolean) =>
    request<CalendarEvent>(`/api/calendar/event${at(e)}`, json('PATCH', { ...zoned(f), scope, tell })),
  deleteEvent: (e: Key, scope: Scope, tell: boolean) =>
    request<void>(`/api/calendar/event${at(e, { scope, tell: String(tell) })}`, { method: 'DELETE' }),
  answer: (e: Key, answer: Answer, scope: 'this' | 'all') =>
    request<void>(`/api/calendar/event/answer${at(e)}`, json('PUT', { answer, scope })),
  invitation: (calendar: string, account: string) =>
    request<EmailInvitation | null>('/api/calendar/invitation', json('POST', { calendar, account })),
  answerInvitation: (calendar: string, account: string, answer: Answer, note?: string) =>
    request<void>('/api/calendar/invitation/answer', json('PUT', { calendar, account, answer, note })),
  trips: () => request<Trip[]>('/api/calendar/trips'),
  trip: (id: string) => request<TripPage>(`/api/calendar/trips/${id}`),
  addTrip: (t: Omit<Trip, 'id'>) => request<Trip>('/api/calendar/trips', json('POST', t)),
  editTrip: (id: string, t: Partial<Omit<Trip, 'id'>> & { removed?: false }) =>
    request<Trip>(`/api/calendar/trips/${id}`, json('PATCH', t)),
  removeTrip: (id: string) => request<void>(`/api/calendar/trips/${id}`, { method: 'DELETE' }),
  /** Kept with a note made offline, so both are sent once there's a connection. */
  tripNote: (id: string, itemId: string, on: boolean) =>
    sendOrKeep<void>(
      { method: on ? 'PUT' : 'DELETE', path: `/api/calendar/trips/${id}/items/${itemId}`, what: 'Change a trip’s notes' },
      () => {},
    ),
  tripLeaveOut: (id: string, key: string, out: boolean) =>
    request<void>(`/api/calendar/trips/${id}/left-out${query({ key })}`, { method: out ? 'PUT' : 'DELETE' }),
  setClear: (day: string, part: Part, clear: boolean) =>
    sendOrKeep<void>({ method: clear ? 'PUT' : 'DELETE', path: `/api/calendar/clear/${day}/${part}`, what: 'Keep time clear' }, () => {}),
}
