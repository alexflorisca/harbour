// @vitest-environment happy-dom
import { useQuery } from '@tanstack/react-query'
import { act, cleanup, renderHook } from '@testing-library/react'
import { toast, type ExternalToast } from 'sonner'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/client'
import { noteReached } from '@/lib/reach'
import { later, page, pass } from '@/testing/hooks'
import { api, type Inbox, type Thread } from './api'
import { KEY, useArchive, useHideArchiving, useUnsubscribe } from './archive'
import { WAITS } from './persist'

vi.mock('sonner', () => ({ toast: Object.assign(vi.fn(), { error: vi.fn(), dismiss: vi.fn() }) }))

const thread = (id: string, from = id) => ({ id, sender: from, address: `${from}@example.com` }) as Thread
/** What is in Gmail's inbox, and which notification each archived conversation belongs to. */
let gmail: Thread[]
let archived: { batch: string; threads: Thread[] }[]
let note: { text: string; opts: ExternalToast } | null

beforeEach(() => {
  vi.useFakeTimers()
  gmail = ['a', 'b', 'c'].map((id) => thread(id))
  archived = []
  const show = (text: unknown, opts: ExternalToast = {}) => ((note = { text: String(text), opts }), '')
  vi.mocked(toast).mockImplementation(show as never)
  vi.mocked(toast.error).mockImplementation(show as never)
  vi.spyOn(api, 'archive').mockImplementation(async (ids, batch) => {
    archived.push({ batch, threads: gmail.filter((t) => ids.includes(t.id)) })
    gmail = gmail.filter((t) => !ids.includes(t.id))
    return { archived: ids.length }
  })
  vi.spyOn(api, 'undo').mockImplementation(async (batch) => {
    const back = archived.filter((a) => a.batch === batch).flatMap((a) => a.threads)
    gmail = [...gmail, ...back]
    return { restored: back.length }
  })
})
afterEach(async () => {
  // Each notification gathers the taps made while it is up, so it is seen off before the next test.
  act(() => note?.opts.onAutoClose?.({} as never))
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

/** The Email page: the inbox as Gmail has it, less what is being archived. */
async function inbox() {
  const { wrapper } = page()
  const { result } = renderHook(
    () => ({
      list: useQuery({ queryKey: KEY, queryFn: async () => ({ new: [...gmail] }) as Inbox, select: useHideArchiving() }).data?.new,
      archive: useArchive(),
      unsubscribe: useUnsubscribe(),
    }),
    { wrapper },
  )
  await pass()
  return {
    ids: () => result.current.list?.map((t) => t.id),
    archive: (...ids: string[]) => act(() => void result.current.archive(ids.map((id) => thread(id)))),
    unsubscribe: (t: Thread) => act(() => void result.current.unsubscribe(t)),
  }
}
const undo = async () => {
  const action = note!.opts.action as { label: string; onClick: () => void }
  expect(action.label).toBe('Undo')
  await act(async () => action.onClick())
  await pass()
}

it('takes a conversation off the page at the tap, before Gmail has answered', async () => {
  const answer = later<{ archived: number }>()
  vi.mocked(api.archive).mockReturnValueOnce(answer.promise)
  const mail = await inbox()
  mail.archive('a')
  await pass()
  expect(mail.ids()).toEqual(['b', 'c'])
  answer.resolve({ archived: 1 })
})

it('puts it back where it was, and says so, when Gmail refuses', async () => {
  vi.mocked(api.archive).mockRejectedValueOnce(new ApiError(403, 'Reconnect Google.'))
  const mail = await inbox()
  mail.archive('b')
  await pass()
  expect(mail.ids()).toEqual(['a', 'b', 'c'])
  expect(note).toMatchObject({
    text: 'Couldn’t archive 1 conversation',
    opts: { description: expect.stringContaining('Reconnect Google.') },
  })
})

const down = () => new ApiError(0, 'Couldn’t reach Harbour. Check the connection.')

it('tries again by itself, saying nothing, while Harbour doesn’t answer', async () => {
  const works = vi.mocked(api.archive).getMockImplementation()!
  vi.mocked(api.archive).mockRejectedValue(down())
  const mail = await inbox()
  mail.archive('a')
  await pass()
  mail.archive('b')
  await pass(10_000)
  // After 0, 1, 3 and 7 seconds.
  expect(api.archive).toHaveBeenCalledTimes(4)
  expect(mail.ids()).toEqual(['c'])
  expect(note).toMatchObject({ text: 'Archiving 2 conversations…', opts: { description: undefined } })

  vi.mocked(api.archive).mockImplementation(works)
  await pass(5_000)
  expect(vi.mocked(api.archive).mock.lastCall![0]).toEqual(['a', 'b'])
  expect(note!.text).toBe('Archived 2 conversations')
  expect(mail.ids()).toEqual(['c'])
  await undo()
  expect(mail.ids()).toEqual(['c', 'a', 'b'])
})

it('gives up after a while with one error, and puts every one of them back', async () => {
  const works = vi.mocked(api.archive).getMockImplementation()!
  vi.mocked(api.archive).mockRejectedValue(down())
  const mail = await inbox()
  for (const id of ['a', 'b', 'c']) mail.archive(id)
  await pass(WAITS.reduce((a, b) => a + b))
  // Tapped after the first request had gone, the other two went with its next try.
  expect(mail.ids()).toEqual(['a', 'b', 'c'])
  expect(note!.text).toBe('Couldn’t archive 3 conversations')
  expect(note!.opts.description).toBe('Couldn’t reach Harbour. Check the connection. They’re back in your inbox.')

  // Archiving one again leaves the old error behind.
  vi.mocked(api.archive).mockImplementation(works)
  mail.archive('a')
  await pass()
  expect(note).toMatchObject({ text: 'Archived 1 conversation', opts: { description: undefined } })
  expect(mail.ids()).toEqual(['b', 'c'])
})

it('tries again at once when Harbour can be reached again', async () => {
  vi.mocked(api.archive).mockRejectedValueOnce(down()).mockRejectedValueOnce(down()).mockRejectedValueOnce(down())
  const mail = await inbox()
  mail.archive('a')
  await pass(3_000)
  expect(api.archive).toHaveBeenCalledTimes(3)
  act(() => noteReached(false))
  await pass()
  expect(api.archive).toHaveBeenCalledTimes(3)
  act(() => noteReached(true))
  await pass()
  expect(note!.text).toBe('Archived 1 conversation')
})

it('undoes every tap its notification counts, and none from before', async () => {
  const mail = await inbox()
  mail.archive('a')
  await pass()
  act(() => note!.opts.onAutoClose!({} as never))
  mail.archive('b')
  mail.archive('c')
  await pass()
  expect(note!.text).toBe('Archived 2 conversations')
  await undo()
  expect(mail.ids()).toEqual(['b', 'c'])
  expect(note!.text).toBe('Put 2 conversations back in the inbox')
})

it('takes away everything from a sender being unsubscribed from, and nobody else’s', async () => {
  gmail = [thread('a', 'shop'), thread('b', 'sam'), thread('c', 'shop')]
  const answer = later<Awaited<ReturnType<typeof api.unsubscribe>>>()
  vi.spyOn(api, 'unsubscribe').mockReturnValue(answer.promise)
  const mail = await inbox()
  mail.unsubscribe(gmail[0])
  await pass()
  expect(mail.ids()).toEqual(['b'])
  answer.reject(new Error('no'))
  await pass()
})

it.each([
  ['done', { sender: 'Shop', status: 'done' }, 'Unsubscribed from Shop', undefined],
  ['unsure', { sender: 'Shop', status: 'check', page: 'https://shop.example/leave' }, 'Asked Shop to unsubscribe you', 'Open page'],
])('says how unsubscribing went: %s', async (_, answer, text, button) => {
  gmail = [thread('a', 'shop'), thread('b', 'sam')]
  vi.spyOn(api, 'unsubscribe').mockImplementation(async () => {
    gmail = gmail.slice(1)
    return answer as never
  })
  const mail = await inbox()
  mail.unsubscribe(gmail[0])
  await pass()
  expect(mail.ids()).toEqual(['b'])
  expect(note!.text).toBe(text)
  expect((note!.opts.action as { label: string } | undefined)?.label).toBe(button)
})

it('puts a sender’s mail back when unsubscribing fails, and says why', async () => {
  gmail = [thread('a', 'shop'), thread('b', 'sam')]
  vi.spyOn(api, 'unsubscribe').mockRejectedValue(new Error('Reconnect Google.'))
  const mail = await inbox()
  mail.unsubscribe(gmail[0])
  await pass()
  expect(mail.ids()).toEqual(['a', 'b'])
  expect(note!.opts.description).toBe('Reconnect Google.')
  expect(note!.text).toBe('Couldn’t unsubscribe from shop')
})

it('says so when Undo doesn’t work, and shows what Gmail has', async () => {
  const mail = await inbox()
  mail.archive('a')
  await pass()
  vi.mocked(api.undo).mockRejectedValueOnce(new Error('Reconnect Google.'))
  await undo()
  expect(note!.text).toBe('Reconnect Google.')
  expect(mail.ids()).toEqual(['b', 'c'])
})
