// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { page, pass } from '@/testing/hooks'
import { api, type Conversation, type Message } from './api'
import { halfWritten } from './halfWritten'
import Reader from './Reader'

const drawn = vi.hoisted(() => vi.fn())
vi.mock('./Body', () => ({
  MessageBody: ({ text }: { text: string }) => {
    drawn()
    return <p>{text}</p>
  },
}))

const message = (id: string, from: string) =>
  ({ id, from, address: `${from}@example.com`, to: 'Robin', at: '2027-01-02T09:00:00Z', text: `From ${from}`, mine: false, unread: false, answer: { to: [], others: [] }, files: [] }) as Message

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal(
    'fetch',
    vi.fn(() => new Promise(() => {})),
  )
  vi.spyOn(api, 'thread').mockResolvedValue({ id: 't1', subject: 'Plans', link: '', messages: [message('m1', 'Sam'), message('m2', 'Priya')] } as unknown as Conversation)
})
afterEach(() => {
  cleanup()
  halfWritten.clear()
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const box = () => screen.getByRole<HTMLTextAreaElement>('textbox', { name: 'Reply' })

it('types a reply without drawing the emails again, and keeps the words when it moves to another one', async () => {
  render(<Reader id="t1" thread={null} canAct onClose={vi.fn()} />, { wrapper: page().wrapper })
  await pass()
  fireEvent.click(screen.getByRole('button', { name: 'Reply to Sam' }))
  await pass()
  drawn.mockClear()
  fireEvent.change(box(), { target: { value: 'See you' } })
  fireEvent.change(box(), { target: { value: 'See you Tuesday' } })
  await pass()
  expect(box().value).toBe('See you Tuesday')
  expect(drawn).not.toHaveBeenCalled()

  fireEvent.click(screen.getByRole('button', { name: 'Reply to Priya' }))
  await pass()
  screen.getByRole('group', { name: 'Replying to Priya' })
  expect(box().value).toBe('See you Tuesday')
})
