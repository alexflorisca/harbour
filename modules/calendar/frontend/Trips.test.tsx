// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { CalendarEvent } from '@/api'
import { page, pass } from '@/testing/hooks'
import { agenda } from './agenda'
import { api, type Day, type TripEntry, type TripPage as Page } from './api'
import TripPage from './TripPage'
import { homeLine, tripDays, tripWait } from './tripWords'

const trip = { id: 't1', title: 'Lisbon', first: '2027-01-15', last: '2027-01-18' }
const event = (id: string, title: string, start: string): CalendarEvent => ({
  id,
  title,
  all_day: false,
  start,
  end: start.replace(/T(\d\d)/, (_, h) => `T${String(Number(h) + 1).padStart(2, '0')}`),
  location: null,
  link: null,
})
const entry = (kind: TripEntry['kind'], e: CalendarEvent, more: Partial<TripEntry> = {}): TripEntry => ({
  key: e.id,
  kind,
  title: e.title,
  number: null,
  ref: null,
  email: null,
  files: [],
  event: e,
  ...more,
})
const full: Page = {
  ...trip,
  connected: true,
  days: [
    {
      day: '2027-01-15',
      entries: [entry('flight', event('a', 'Flight to Lisbon', '2027-01-15T06:50:00'), { ref: 'K7Q2MX', email: 'mail1' })],
    },
    { day: '2027-01-16', entries: [] },
    { day: '2027-01-17', entries: [] },
    { day: '2027-01-18', entries: [entry('event', event('b', 'Dentist', '2027-01-18T09:00:00'))] },
  ],
  left_out: [],
  notes: [],
  mentions: [],
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date(2026, 11, 24, 10, 0))
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

it('says how far off a trip is, then how far into it today is, then nothing', () => {
  const on = (m: number, d: number) => tripWait(trip, new Date(2027, m, d, 12))
  expect([on(-1, 24), on(0, 5), on(0, 14), on(0, 15), on(0, 18), on(0, 19)]).toEqual([
    'In 3 weeks',
    'In 10 days',
    'Tomorrow',
    'Day 1 of 4',
    'Day 4 of 4',
    '',
  ])
  expect(tripDays(trip, new Date(2027, 0, 1))).toBe('Fri 15 to Mon 18 January')
})

it('has a line for Home only from the day before until the last day', () => {
  expect(['2027-01-14', '2027-01-15', '2027-01-16', '2027-01-18', '2027-01-19'].map((d) => homeLine(trip, d)?.rest)).toEqual([
    ' starts tomorrow',
    ' starts today',
    ' until Monday',
    ' ends today',
    undefined,
  ])
})

it('names a trip once in what’s coming, then beside its days', () => {
  const day = (d: string, more: Partial<Day> = {}): Day => ({ day: d, events: [], tasks: [], reminders: [], clear: [], ...more })
  const blocks = agenda(
    [
      day('2027-01-14'),
      day('2027-01-15', { trips: [trip] }),
      day('2027-01-16', { trips: [trip] }),
      // Days kept on the device from before there were trips don't have any.
      day('2027-01-19', { trips: undefined }),
      day('2027-01-20', { tasks: [{ id: 'x', text: 'Unpack' }] }),
    ],
    new Date(2027, 0, 14, 9),
  )
  expect(blocks.map((b) => [b.kind, b.kind === 'day' ? b.trips.length : 0, b.during])).toEqual([
    ['day', 0, []],
    ['day', 1, []],
    ['open', 0, ['Lisbon']],
    ['open', 0, []],
    ['day', 0, []],
  ])
})

it('shows each day’s bookings, closes up empty days, and leaves out what isn’t part of it', async () => {
  vi.spyOn(api, 'trip').mockResolvedValue(full)
  const leave = vi.spyOn(api, 'tripLeaveOut').mockResolvedValue()
  render(<TripPage id="t1" />, { wrapper: page().wrapper })
  await pass()
  screen.getByRole('region', { name: 'Friday 15 January' })
  screen.getByTitle('Copy the booking reference')
  expect(screen.getByRole('link', { name: 'Email' }).getAttribute('href')).toBe('/?item=mail1')
  screen.getByText('16 and 17 January')

  vi.spyOn(api, 'trip').mockReturnValue(new Promise(() => {}))
  fireEvent.click(screen.getByRole('button', { name: 'Leave Dentist out of the trip' }))
  await pass()
  expect(leave).toHaveBeenCalledWith('t1', 'b', true)
  expect(screen.queryByText('Dentist')).toBeNull()
  screen.getByText(/1 thing left out/)
})

it('folds the days gone by while the trip is under way', async () => {
  vi.setSystemTime(new Date(2027, 0, 17, 10, 0))
  vi.spyOn(api, 'trip').mockResolvedValue(full)
  render(<TripPage id="t1" />, { wrapper: page().wrapper })
  await pass()
  expect(screen.queryByText('Flight to Lisbon')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '2 earlier days' }))
  screen.getByText('Flight to Lisbon')
})
