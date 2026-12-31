import type { CalendarEvent } from '../api'

/** Where an event opens: over the calendar, also when it's a booking from an email that Google Calendar doesn't have.
 * The server writes the same address for search and Ask (`page_of` in gcal.py). */
export function eventPage(e: Pick<CalendarEvent, 'id' | 'account_id'>): string {
  return `/calendar?${new URLSearchParams({ event: e.id, ...(e.account_id ? { account: e.account_id } : {}) })}`
}
