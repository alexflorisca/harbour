// @vitest-environment happy-dom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { addDays, parseISO } from 'date-fns'
import { useNavigate } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { page, pass } from '@/testing/hooks'
import { api } from './api'
import CalendarPage from './Calendar'
import { DAYS_BEFORE, iso } from './dates'
import { download, knownDays } from './offline'

const answer = async (start: string, count: number) => ({
  connected: true,
  days: Array.from({ length: count }, (_, i) => ({
    day: iso(addDays(parseISO(start), i)),
    events: [],
    tasks: [],
    reminders: [],
    clear: [],
  })),
})

beforeEach(() => {
  vi.useFakeTimers()
  // A Monday, when the days before today fall outside the month view's weeks.
  vi.setSystemTime(new Date(2026, 11, 21, 10, 0))
  vi.spyOn(api, 'days').mockImplementation(answer)
  vi.spyOn(api, 'trips').mockResolvedValue([])
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const view = () => screen.getByRole('tab', { selected: true }).textContent

it('opens on Upcoming, whatever was showing when it was left', async () => {
  const { wrapper } = page()
  const first = render(<CalendarPage />, { wrapper })
  await pass()
  expect(view()).toBe('Upcoming')
  screen.getByRole('region', { name: 'Monday 21 December' })

  fireEvent.click(screen.getByRole('tab', { name: 'Month' }))
  await pass()
  expect(view()).toBe('Month')
  first.unmount()

  render(<CalendarPage />, { wrapper })
  await pass()
  expect(view()).toBe('Upcoming')
})

it('goes back to Upcoming, from the new day, when the app is opened again another day', async () => {
  render(<CalendarPage />, { wrapper: page().wrapper })
  await pass()
  fireEvent.click(screen.getByRole('tab', { name: 'Week' }))

  vi.setSystemTime(new Date(2026, 11, 23, 8, 0))
  await act(async () => void document.dispatchEvent(new Event('visibilitychange')))
  await pass()
  expect(view()).toBe('Upcoming')
  screen.getByRole('region', { name: 'Wednesday 23 December' })
  expect(screen.queryByRole('region', { name: 'Monday 21 December' })).toBeNull()
})

it('opens a day from its heading, and comes back to today', async () => {
  vi.mocked(api.days).mockImplementation(async (start, count) => {
    const got = await answer(start, count)
    return { ...got, days: got.days.map((d) => (d.day === '2026-12-24' ? { ...d, tasks: [{ id: 't', text: 'Wrap' }] } : d)) }
  })
  render(<CalendarPage />, { wrapper: page().wrapper })
  await pass()
  fireEvent.click(screen.getByRole('button', { name: /Thursday/, description: 'Open this day' }))
  await pass()
  expect(view()).toBe('Day')
  expect(screen.getAllByRole('heading', { level: 2 })[0].textContent).toContain('24 December')

  fireEvent.click(screen.getByRole('tab', { name: 'Upcoming' }))
  fireEvent.click(screen.getByRole('tab', { name: 'Day' }))
  await pass()
  expect(screen.getAllByRole('heading', { level: 2 })[0].textContent).toContain('21 December')
})

it('loads further ahead as the end of the list comes into view, for a year at most', async () => {
  let reached = () => {}
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(seen: (entries: { isIntersecting: boolean }[]) => void) {
        reached = () => seen([{ isIntersecting: true }])
      }
      observe() {}
      disconnect() {
        reached = () => {}
      }
    },
  )
  render(<CalendarPage />, { wrapper: page().wrapper })
  await pass()
  const furthest = () =>
    vi
      .mocked(api.days)
      .mock.calls.map(([start]) => start)
      .sort()
      .at(-1)
  expect(furthest()).toBe('2026-12-21')
  for (let n = 0; n < 8; n++) {
    act(() => reached())
    await pass()
  }
  expect(furthest()).toBe('2027-09-27')
  screen.getByText('Nothing planned in the next year.')
  vi.unstubAllGlobals()
})

it('has the days it opens on when offline, today and later in the week', async () => {
  const { qc } = page()
  await download(qc)
  for (const today of ['2026-12-21', '2026-12-22', '2026-12-27']) {
    expect(knownDays(qc, today, 28)?.days).toHaveLength(28)
    expect(knownDays(qc, iso(addDays(parseISO(today), -DAYS_BEFORE)), 7)?.days).toHaveLength(7)
  }
})

it('names today by its weekday and date, and still says it is today to a screen reader', async () => {
  render(<CalendarPage />, { wrapper: page().wrapper })
  await pass()
  expect(screen.getByRole('button', { name: /, Today, open$/ }).textContent).toBe('Mon 21')
})

function BackButton() {
  const navigate = useNavigate()
  return <button onClick={() => navigate(-1)}>The phone’s Back</button>
}

it('goes back from a day to the view it was opened from', async () => {
  const { wrapper } = page()
  render(
    <>
      <CalendarPage />
      <BackButton />
    </>,
    { wrapper },
  )
  await pass()
  fireEvent.click(screen.getByRole('tab', { name: 'Week' }))
  await pass()
  fireEvent.click(screen.getAllByRole('button', { name: /Wednesday/ })[0])
  await pass()
  expect(view()).toBe('Day')
  fireEvent.click(screen.getByText('The phone’s Back'))
  await pass()
  expect(view()).toBe('Week')
})
