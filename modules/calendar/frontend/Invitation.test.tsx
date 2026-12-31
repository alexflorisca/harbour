// @vitest-environment happy-dom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ApiError } from '@/api'
import { setOpener } from '@/lib/openLink'
import { page, pass } from '@/testing/hooks'
import { api, type EmailInvitation } from './api'
import Invitation from './Invitation'
import { googleAsks } from './words'

const invited = (more: Partial<EmailInvitation> = {}): EmailInvitation => ({
  state: 'open',
  event: {
    id: 'party',
    account_id: '',
    title: 'Party',
    all_day: false,
    start: '2027-01-23T12:30:00',
    end: '2027-01-23T13:30:00',
    location: 'Harbour Cafe',
    link: null,
  },
  my_answer: 'none',
  my_note: '',
  ...more,
})
const google = (rst: number) => `https://calendar.google.com/calendar/event?action=RESPOND&eid=abc&rst=${rst}&tok=x`

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date(2027, 0, 10, 10, 0))
  vi.spyOn(api, 'answerInvitation').mockResolvedValue()
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

let link: (href: string) => boolean
async function open(d: EmailInvitation | null) {
  vi.spyOn(api, 'invitation').mockResolvedValue(d)
  const { qc } = page()
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/email']}>
        <Invitation id="m1" calendar="ICS" account="">
          {(onLink) => {
            link = onLink
            return <p>The email</p>
          }}
        </Invitation>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await pass()
  await pass()
}
const press = async (name: string) => {
  await act(async () => void fireEvent.click(screen.getByRole('button', { name })))
  await pass()
}

it('is answered in the email, with a note', async () => {
  await open(invited())
  screen.getByText('12:30 – 13:30')
  await press('Add a note')
  fireEvent.change(screen.getByLabelText('Note'), { target: { value: ' Bringing cake ' } })
  await press('Yes')
  expect(api.answerInvitation).toHaveBeenCalledExactlyOnceWith('ICS', '', 'yes', 'Bringing cake')
})

it('answers from the email’s own buttons, and opens the event from its links', async () => {
  await open(invited())
  await act(async () => void expect(link(google(3))).toBe(true))
  await pass()
  expect(api.answerInvitation).toHaveBeenCalledExactlyOnceWith('ICS', '', 'maybe', undefined)
  expect(link('https://example.com/')).toBe(false)
  const opened = vi.fn(() => true)
  setOpener(opened)
  await act(async () => void expect(link('https://calendar.google.com/calendar/event?action=VIEW&eid=abc')).toBe(true))
  expect(opened).toHaveBeenCalledExactlyOnceWith('/calendar?event=party', false)
})

it('says the answer wasn’t sent by going back to how it was', async () => {
  vi.mocked(api.answerInvitation).mockRejectedValue(new ApiError(502, 'Google isn’t answering'))
  await open(invited())
  await press('No')
  await pass()
  expect(screen.getByRole('button', { name: 'No' }).getAttribute('aria-pressed')).toBe('false')
})

it.each([
  ['cancelled', invited({ state: 'cancelled' }), 'This event was cancelled.'],
  ['over', invited({ event: { ...invited().event!, start: '2027-01-02T12:30:00', end: '2027-01-02T13:30:00' } }), '12:30 – 13:30'],
])('can’t be answered once it is %s', async (_, d, words) => {
  await open(d)
  screen.getByText(words)
  expect(screen.queryByRole('group')).toBeNull()
  // Google's page then says why.
  expect(link(google(1))).toBe(false)
})

it('leaves an email with nothing to answer as it is', async () => {
  await open(null)
  screen.getByText('The email')
  expect(screen.queryByRole('region')).toBeNull()
})

it('knows Google Calendar’s links from others', () => {
  expect([1, 2, 3, 9].map((n) => googleAsks(google(n)))).toEqual(['yes', 'no', 'maybe', null])
  expect(googleAsks('https://calendar.google.com.example.com/calendar/event?action=RESPOND&rst=1')).toBeNull()
  expect(googleAsks('https://www.google.com/calendar/event?action=VIEW&eid=abc')).toBe('open')
})
