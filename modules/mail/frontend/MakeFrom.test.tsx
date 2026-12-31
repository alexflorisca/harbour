// @vitest-environment happy-dom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api as app, type Task } from '@/api'
import { later, page, pass } from '@/testing/hooks'
import { api, type Conversation, type ToDo } from './api'
import MakeFrom from './MakeFrom'

const LINK = 'https://mail.google.com/mail/u/0/#all/18c1f0a2b3c4d5e6'
const c = { id: 't1', subject: 'Re: The flat', link: LINK, messages: [{ id: 'm1' }] } as unknown as Conversation
const task = (text: string, due: string | null = null) =>
  ({ type: 'task', text, due, time: null, repeat: null, list: null, priority: 0 }) as const
const read: ToDo = {
  tasks: [task('Send Sam the lease', '2027-01-15'), task('Bring the keys')],
  event: { title: 'Flat viewing', day: '2027-01-16', at: '18:00', minutes: null, last: null, location: '4 Quay St' },
  private: false,
}

let answer: ReturnType<typeof later<ToDo>>
beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date(2027, 0, 11, 10, 0))
  answer = later<ToDo>()
  vi.spyOn(api, 'toDo').mockReturnValue(answer.promise)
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

async function open(kind: 'task' | 'event') {
  const closed = vi.fn()
  render(<MakeFrom c={c} kind={kind} onClose={closed} />, { wrapper: page().wrapper })
  await pass()
  return closed
}
const arrive = async () => {
  await act(async () => answer.resolve(read))
  await pass()
}
const words = () => screen.getAllByLabelText<HTMLTextAreaElement>('Edit').map((e) => e.value)

it('starts from the subject, fills in what the email asks for, and links the tasks to it', async () => {
  const apply = vi.spyOn(app, 'voiceApply').mockResolvedValue({ tasks: [{} as Task], notes: [], failed: [] })
  const closed = await open('task')
  expect(words()).toEqual(['The flat'])
  await arrive()
  expect(words()).toEqual(['Send Sam the lease', 'Bring the keys'])
  expect(apply).not.toHaveBeenCalled()

  fireEvent.click(screen.getByLabelText('Add “Bring the keys”'))
  fireEvent.click(screen.getByRole('button', { name: 'Add 1 task' }))
  await pass()
  expect(apply).toHaveBeenCalledWith([{ ...read.tasks[0], link: LINK, link_title: 'Re: The flat' }])
  expect(closed).toHaveBeenCalled()
})

it('leaves what was typed alone when the email has been read', async () => {
  await open('task')
  fireEvent.change(screen.getByLabelText('Edit'), { target: { value: 'Ring Sam' } })
  await arrive()
  expect(words()).toEqual(['Ring Sam'])
})

it('fills in the event unless it was changed by hand', async () => {
  await open('event')
  const title = () => screen.getByLabelText<HTMLInputElement>('Event').value
  expect(title()).toBe('The flat')
  await arrive()
  expect(title()).toBe('Flat viewing')
  expect(screen.getByLabelText<HTMLInputElement>('Starts').value).toBe('18:00')
  expect(screen.getByLabelText<HTMLInputElement>('Place').value).toBe('4 Quay St')
  screen.getByRole('button', { name: 'Day: Saturday, 16 Jan' })
  cleanup()

  answer = later<ToDo>()
  vi.mocked(api.toDo).mockReturnValue(answer.promise)
  await open('event')
  fireEvent.change(screen.getByLabelText('Event'), { target: { value: 'Tea with Sam' } })
  await arrive()
  expect(title()).toBe('Tea with Sam')
})
