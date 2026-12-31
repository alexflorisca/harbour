// @vitest-environment happy-dom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { addDays, parseISO } from 'date-fns'
import type { ReactNode } from 'react'
import { QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api as app, ApiError, type CalendarEvent, type Reminder } from '@/api'
import { Harbour } from '@/testing/Harbour'
import { page, pass } from '@/testing/hooks'
import { api, type EventDetails } from './api'
import CalendarPage from './Calendar'
import { iso } from './dates'
import EventForm, { changed } from './EventForm'
import { dragged } from './useDragEvent'

const base: CalendarEvent = {
  id: 'lunch',
  account_id: '',
  title: 'Lunch',
  all_day: false,
  start: '2026-12-22T12:30:00',
  end: '2026-12-22T13:30:00',
  location: 'Harbour Cafe',
  link: 'https://calendar.google.com/x',
  editable: true,
  repeats: false,
  guests: 0,
}
const full = (more: Partial<EventDetails> = {}): EventDetails => ({
  ...base,
  people: [],
  invited_by: null,
  my_answer: null,
  notes: [{ text: 'Bring ideas' }],
  files: [],
  calendar: null,
  note: null,
  ...more,
})

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date(2026, 11, 21, 10, 0))
  vi.spyOn(api, 'days').mockImplementation(async (start, count) => ({
    connected: true,
    days: Array.from({ length: count }, (_, i) => iso(addDays(parseISO(start), i))).map((day) => ({
      day,
      events: day === '2026-12-22' ? [base] : [],
      tasks: [],
      reminders: [],
      clear: [],
    })),
  }))
  vi.spyOn(api, 'editEvent').mockResolvedValue(base)
  vi.spyOn(api, 'deleteEvent').mockResolvedValue()
  vi.spyOn(api, 'answer').mockResolvedValue()
  vi.spyOn(app, 'capabilities').mockResolvedValue({} as never)
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

async function open(details: EventDetails | ApiError, at = '/calendar?event=lunch') {
  const event = vi.spyOn(api, 'event')
  if (details instanceof ApiError) event.mockRejectedValue(details)
  else event.mockResolvedValue(details)
  window.history.replaceState(null, '', at)
  const { qc } = page()
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>
      <Harbour>{children}</Harbour>
    </QueryClientProvider>
  )
  render(<CalendarPage />, { wrapper })
  await pass()
  await pass()
}
const button = (name: string | RegExp) => screen.getByRole('button', { name })
const press = async (name: string | RegExp) => {
  await act(async () => void fireEvent.click(button(name)))
  await pass()
}

it('opens from its address and from the calendar, and closes back to it', async () => {
  await open(full())
  screen.getByRole('dialog', { name: 'Lunch' })
  screen.getByText('Bring ideas')
  await press('Close')
  expect(screen.queryByRole('dialog')).toBeNull()
  fireEvent.click(screen.getByText('Lunch'))
  await pass()
  screen.getByRole('dialog', { name: 'Lunch' })
  await press('Close')
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(screen.getByRole('tab', { selected: true }).textContent).toBe('Upcoming')
})

it('says so when the event is gone', async () => {
  await open(new ApiError(404, 'gone'), '/calendar?event=old')
  screen.getByText('This event is gone')
})

it('sends only what was changed, without asking when there’s nothing to ask', async () => {
  await open(full())
  await press('Edit')
  expect((button('Save') as HTMLButtonElement).disabled).toBe(true)
  fireEvent.change(screen.getByRole('textbox', { name: 'Event' }), { target: { value: 'Long lunch' } })
  await press('Save')
  expect(api.editEvent).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ id: 'lunch' }), { title: 'Long lunch' }, 'this', false)
})

it('keeps what was typed when saving fails', async () => {
  await open(full())
  vi.mocked(api.editEvent).mockRejectedValue(new ApiError(502, 'No'))
  await press('Edit')
  fireEvent.change(screen.getByRole('textbox', { name: 'Event' }), { target: { value: 'Long lunch' } })
  await press('Save')
  expect((screen.getByRole('textbox', { name: 'Event' }) as HTMLInputElement).value).toBe('Long lunch')
  button('Save')
})

it('asks which ones and whether to email the guests before a change to them', async () => {
  vi.spyOn(api, 'repeat').mockResolvedValue({ repeat: 'weekly', until: null })
  await open(full({ repeats: true, guests: 1, people: [{ name: 'Sam', email: 'sam@work.example', answer: 'yes' }] }))
  await press('Edit')
  await press('Day after')
  await press('Save')
  expect(api.editEvent).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('radio', { name: 'This and later ones' }))
  fireEvent.click(screen.getByRole('checkbox'))
  await press('Save')
  expect(api.editEvent).toHaveBeenCalledExactlyOnceWith(
    expect.anything(),
    { day: '2026-12-23', at: '12:30', minutes: 60 },
    'following',
    false,
  )
})

it('deletes only once that is confirmed', async () => {
  await open(full())
  await press('Delete')
  expect(api.deleteEvent).not.toHaveBeenCalled()
  await press('Delete')
  expect(api.deleteEvent).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ id: 'lunch' }), 'this', false)
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('answers an invitation, and can’t change someone else’s event', async () => {
  await open(full({ editable: false, my_answer: 'none', invited_by: 'Sam' }))
  expect(screen.queryByRole('button', { name: 'Edit' })).toBeNull()
  await press('Maybe')
  expect(api.answer).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ id: 'lunch' }), 'maybe', 'this')
})

it('drags to the quarter hour, within the day', () => {
  const at = { from: 600, to: 660 }
  expect(dragged(at, 52, false)).toEqual({ from: 645, to: 705 })
  expect(dragged(at, -5000, false)).toEqual({ from: 0, to: 60 })
  expect(dragged(at, 5000, false)).toEqual({ from: 1380, to: 1440 })
  expect(dragged(at, 20, true)).toEqual({ from: 600, to: 675 })
  expect(dragged(at, -500, true)).toEqual({ from: 600, to: 615 })
})

it('says who was invited before the guests were changed, so others added meanwhile stay', () => {
  const v = { title: 'Lunch', day: '2027-03-04', at: null, minutes: 60, days: 1, location: '', notes: '', until: null, meet: false }
  const guest = (email: string) => ({ name: '', email })
  const from = { ...v, repeat: 'never' as const, guests: [guest('sam@work.example')] }
  expect(changed(from, { ...from, guests: [...from.guests, guest('lee@work.example')] })).toEqual({
    guests: ['sam@work.example', 'lee@work.example'],
    guests_were: ['sam@work.example'],
  })
})

it('takes away a booking from an email without asking Google, and can add it there', async () => {
  const booking = full({ id: 'reminder:r1', reminder_id: 'r1', title: 'Clinic', editable: undefined, link: null })
  vi.spyOn(app, 'capabilities').mockResolvedValue({ calendar_connected: true } as Awaited<ReturnType<typeof app.capabilities>>)
  const add = vi.spyOn(app, 'reminderToCalendar').mockResolvedValue({} as Reminder)
  const remove = vi.spyOn(app, 'deleteReminder').mockResolvedValue()
  await open(booking, '/calendar?event=reminder:r1')
  await press('Add to Google Calendar')
  expect(add).toHaveBeenCalledExactlyOnceWith('r1', undefined)
  expect(screen.queryByRole('dialog')).toBeNull()
  cleanup()

  await open(booking, '/calendar?event=reminder:r1')
  expect(screen.queryByRole('button', { name: 'Edit' })).toBeNull()
  await press('Remove')
  await press('Remove')
  expect(remove).toHaveBeenCalledExactlyOnceWith('r1')
  expect(api.deleteEvent).not.toHaveBeenCalled()
})

it('says beside the button why Google Calendar did not take a booking, and where to put it right', async () => {
  const booking = full({ id: 'reminder:r1', reminder_id: 'r1', title: 'Clinic', editable: undefined, link: null })
  vi.spyOn(app, 'capabilities').mockResolvedValue({ calendar_connected: true } as Awaited<ReturnType<typeof app.capabilities>>)
  const add = vi.spyOn(app, 'reminderToCalendar').mockRejectedValueOnce(new ApiError(502, 'Try again in a moment.'))
  await open(booking, '/calendar?event=reminder:r1')
  await press('Add to Google Calendar')
  expect(screen.getByRole('alert').textContent).toBe('It wasn’t added. Try again in a moment.')

  add.mockRejectedValueOnce(new ApiError(403, 'Reconnect'))
  await press('Add to Google Calendar')
  expect(screen.getByRole('alert').textContent).toContain('Google needs you to allow this again.')
  expect(screen.getByRole('button', { name: 'Reconnect in Settings' })).toBeTruthy()

  add.mockResolvedValueOnce({} as Reminder)
  await press('Add to Google Calendar')
  expect(screen.queryByRole('dialog')).toBeNull()
})

const several = {
  calendar_connected: true,
  calendars: [
    { id: '', name: 'Home' },
    { id: 'g-work', name: 'Work' },
  ],
  calendar_writer: '',
} as Awaited<ReturnType<typeof app.capabilities>>

it('asks which calendar a booking goes to when there are several', async () => {
  const booking = full({ id: 'reminder:r1', reminder_id: 'r1', title: 'Clinic', editable: undefined, link: null })
  vi.spyOn(app, 'capabilities').mockResolvedValue(several)
  const add = vi.spyOn(app, 'reminderToCalendar').mockResolvedValue({} as Reminder)
  await open(booking, '/calendar?event=reminder:r1')
  await press('Add to Google Calendar')
  expect(add).not.toHaveBeenCalled()
  await act(async () => fireEvent.click(screen.getByRole('menuitem', { name: 'Work' })))
  expect(add).toHaveBeenCalledExactlyOnceWith('r1', 'g-work')
})

it('says which calendar a new event goes to, and lets it be changed', async () => {
  vi.spyOn(app, 'capabilities').mockResolvedValue(several)
  const add = vi.spyOn(api, 'addEvent').mockResolvedValue(base)
  render(<EventForm draft={{ day: '2026-12-22', at: '15:00', title: 'Review' }} onClose={() => {}} onSaved={() => {}} />, {
    wrapper: page().wrapper,
  })
  await pass(50)
  await press('Calendar: Home')
  await act(async () => fireEvent.click(screen.getByRole('menuitemradio', { name: 'Work' })))
  expect(screen.getByRole('button', { name: 'Calendar: Work' })).toBeTruthy()
  await press('Add event')
  expect(add.mock.calls[0][3]).toBe('g-work')
})

it('shows the email it was made from once, before the others', async () => {
  const email = (id: string, title: string) => ({
    title,
    from: 'Sam',
    at: '2026-12-01T09:00:00Z',
    link: `https://mail.google.com/mail/#all/${id}`,
  })
  await open(
    full({
      source: { title: 'Lunch?', link: 'https://mail.google.com/mail/?authuser=me#all/a1' },
      related: { named: [], tasks: [], notes: [], mail: null, emails: [email('b2', 'The menu'), email('a1', 'Lunch?')] },
    }),
  )
  const cards = screen.getAllByRole('link').filter((l) => l.getAttribute('href')?.startsWith('https://mail.google.com'))
  expect(cards.map((c) => c.textContent)).toEqual([expect.stringContaining('Lunch?'), expect.stringContaining('The menu')])
})
