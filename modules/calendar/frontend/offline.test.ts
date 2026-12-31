// @vitest-environment happy-dom
import type { QueryClient } from '@tanstack/react-query'
import { addDays, parseISO } from 'date-fns'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api as app, type CalendarEvent } from '@/api'
import { page, later } from '@/testing/hooks'
import { api, type Days, type EventDetails } from './api'
import { eventKey, knownEvent } from './changes'
import { iso } from './dates'
import { catchUp, download, knownDays, tripKey } from './offline'

/** The calendar as the server has it. */
let server: { version: string; error?: string; events: CalendarEvent[] }
let opened: string[]

const event = (id: string, day: string, updated = '2026-12-01T00:00:00.000Z', title = id) =>
  ({ id, account_id: '', title, updated, all_day: false, start: `${day}T12:00:00`, end: `${day}T13:00:00` }) as CalendarEvent
const answer = (start: string, count: number): Days => ({
  version: server.version,
  connected: true,
  error: server.error,
  days: Array.from({ length: count }, (_, i) => iso(addDays(parseISO(start), i))).map((day) => ({
    day,
    events: server.error ? [] : server.events.filter((e) => e.start.startsWith(day)),
    tasks: [],
    reminders: [],
    clear: [],
  })),
})

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date(2026, 11, 21, 10, 0))
  server = { version: '1', events: [event('lunch', '2026-12-22'), event('party', '2027-01-18'), event('summer', '2027-07-01')] }
  opened = []
  vi.spyOn(api, 'days').mockImplementation(async (start, count) => answer(start, count))
  vi.spyOn(api, 'event').mockImplementation(async (e) => {
    opened.push(e.id)
    return server.events.find((x) => x.id === e.id) as EventDetails
  })
  vi.spyOn(api, 'trips').mockResolvedValue([])
  vi.spyOn(app, 'calendarToday').mockImplementation(async () => ({ version: server.version, connected: true, events: [] }))
})
afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const start = async () => {
  const { qc } = page()
  await catchUp(qc, '1')
  await download(qc)
  opened = []
  return qc
}
const details = (qc: QueryClient, id: string) => qc.getQueryData<EventDetails>(eventKey({ id, account_id: '' }))

it('keeps the whole of the coming month’s events, and asks for each once', async () => {
  const { qc } = page()
  await download(qc)
  expect(opened).toEqual(['lunch', 'party'])
  await download(qc)
  expect(opened).toEqual(['lunch', 'party'])
})

it('reads a changed event again, and only that one', async () => {
  const qc = await start()
  server = { version: '2', events: [event('lunch', '2026-12-23', '2026-12-21T09:59:00.000Z', 'Late lunch'), ...server.events.slice(1)] }
  await catchUp(qc, '2')
  expect(opened).toEqual(['lunch'])
  expect(details(qc, 'lunch')?.title).toBe('Late lunch')
  expect(knownDays(qc, '2026-12-22', 2)?.days.map((d) => d.events.length)).toEqual([0, 1])
})

it('forgets a deleted event everywhere', async () => {
  const qc = await start()
  // A week looked at earlier, which isn't one of those read ahead.
  qc.setQueryData(['calendar', 'days', '2026-12-22', 7], answer('2026-12-22', 7))
  server = { version: '2', events: server.events.slice(1) }
  await catchUp(qc, '2')
  expect(details(qc, 'lunch')).toBeUndefined()
  expect(knownEvent(qc, 'lunch', '')).toBeUndefined()
  expect(qc.getQueryData(['calendar', 'days', '2026-12-22', 7])).toBeUndefined()
  expect(details(qc, 'party')).toBeDefined()
})

it('keeps events when Google can’t be reached, as they haven’t been deleted', async () => {
  const qc = await start()
  server = { ...server, version: '2', error: 'Google Calendar 503' }
  await catchUp(qc, '2')
  expect(details(qc, 'lunch')).toBeDefined()
})

it('finds days that a change overtook on their way here', async () => {
  const qc = await start()
  // Asked for before the change, and here after it.
  const slow = later<Days>()
  const old = answer('2026-12-21', 42)
  vi.mocked(api.days).mockImplementationOnce(() => slow.promise)
  const asked = qc.fetchQuery({ queryKey: ['calendar', 'days', '2026-12-21', 42], queryFn: () => api.days('2026-12-21', 42), staleTime: 0 })
  server = { version: '2', events: server.events.slice(1) }
  slow.resolve(old)
  await asked
  expect(knownEvent(qc, 'lunch', '')).toBeDefined()
  await catchUp(qc, '2')
  expect(knownEvent(qc, 'lunch', '')).toBeUndefined()
})

it('does nothing while the calendar stays the same', async () => {
  const qc = await start()
  vi.mocked(api.days).mockClear()
  await catchUp(qc, '1')
  expect(api.days).not.toHaveBeenCalled()
})

it('finds an event with a trip kept too, whose days have bookings rather than events', () => {
  const { qc } = page()
  const lunch = event('lunch', '2026-12-22')
  qc.setQueryData(['calendar', 'days', '2026-12-22', 1], { days: [{ day: '2026-12-22', events: [lunch] }] }, { updatedAt: 1 })
  qc.setQueryData(tripKey('lisbon'), { days: [{ day: '2026-12-28', entries: [] }] }, { updatedAt: 2 })
  expect(knownEvent(qc, 'lunch', '')).toEqual(lunch)
})
