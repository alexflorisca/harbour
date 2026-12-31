// @vitest-environment happy-dom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { later, page, pass } from '@/testing/hooks'
import { api, type Conversation, type FoundEvent } from './api'
import MakeEvent from './MakeEvent'

const LINK = 'https://mail.google.com/mail/u/0/#all/18c1f0a2b3c4d5e6'
const c = { id: 't1', subject: 'Re: The flat', link: LINK, messages: [{ id: 'm1' }] } as unknown as Conversation
const read: FoundEvent = {
  event: { title: 'Flat viewing', day: '2027-01-16', at: '18:00', minutes: null, last: null, location: '4 Quay St' },
  private: false,
}

let answer: ReturnType<typeof later<FoundEvent>>
beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date(2027, 0, 11, 10, 0))
  answer = later<FoundEvent>()
  vi.spyOn(api, 'foundEvent').mockReturnValue(answer.promise)
  // Every request the calendar and the app's settings make goes unanswered: neither is needed.
  vi.stubGlobal(
    'fetch',
    vi.fn(() => new Promise(() => {})),
  )
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

async function open() {
  render(<MakeEvent c={c} onClose={vi.fn()} />, { wrapper: page().wrapper })
  await pass()
}
const arrive = async () => {
  await act(async () => answer.resolve(read))
  await pass()
}

it('fills in the event unless it was changed by hand', async () => {
  await open()
  const title = () => screen.getByLabelText<HTMLInputElement>('Event').value
  expect(title()).toBe('The flat')
  await arrive()
  expect(title()).toBe('Flat viewing')
  expect(screen.getByLabelText<HTMLInputElement>('Starts').value).toBe('18:00')
  expect(screen.getByLabelText<HTMLInputElement>('Place').value).toBe('4 Quay St')
  screen.getByRole('button', { name: 'Day: Saturday, 16 Jan' })
  cleanup()

  answer = later<FoundEvent>()
  vi.mocked(api.foundEvent).mockReturnValue(answer.promise)
  await open()
  fireEvent.change(screen.getByLabelText('Event'), { target: { value: 'Tea with Sam' } })
  await arrive()
  expect(title()).toBe('Tea with Sam')
})
