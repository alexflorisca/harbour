// @vitest-environment happy-dom
import { useQuery } from '@tanstack/react-query'
import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { noteReached } from '@/lib/reach'
import { page, pass } from '@/testing/hooks'
import { readAhead, threadKey, useOpened, useReadAhead } from './ahead'
import { api, type Conversation, type Inbox, type Thread } from './api'
import { KEY } from './archive'

const row = (id: string, at = '2026-12-21T09:00:00+00:00') => ({ id, at }) as Thread
const inbox = (more: Partial<Inbox>) => ({ granted: true, important: [], new: [], feed: [], promo: [], paper: [], later: [], ...more }) as Inbox
const email = (id: string, at = '2026-12-21T09:00:00+00:00') => ({ id, messages: [{ id: `${id}-1`, at }] }) as Conversation

let asked: string[]
beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-12-21T10:00:00Z'))
  asked = []
  vi.spyOn(api, 'threadAhead').mockImplementation(async (id) => (asked.push(id), email(id)))
})
afterEach(() => {
  cleanup()
  noteReached(true)
  vi.useRealTimers()
  vi.restoreAllMocks()
})

it('reads the inbox before it is opened, people first, and nothing twice', async () => {
  const { qc } = page()
  qc.setQueryData(KEY, inbox({ paper: [row('receipt')], feed: [row('news')], important: [row('sam')], later: [row('reply')] }))
  await readAhead(qc)
  expect(asked).toEqual(['reply', 'sam', 'news', 'receipt'])
  expect(qc.getQueryData(threadKey('sam'))).toEqual(email('sam'))
  // Marking one read asks for everything about email to be looked at again, which isn't a reason to fetch it all.
  await qc.invalidateQueries({ queryKey: KEY })
  await readAhead(qc)
  expect(asked).toHaveLength(4)
})

it('reads a conversation again once someone has written in it', async () => {
  const { qc, wrapper } = page()
  const { rerender } = renderHook(({ v }) => useReadAhead(v), { wrapper, initialProps: { v: undefined as Inbox | undefined } })
  const show = async (v: Inbox) => {
    act(() => qc.setQueryData(KEY, v))
    rerender({ v })
    await pass()
  }
  await show(inbox({ important: [row('sam')] }))
  await show(inbox({ important: [row('sam')] }))
  expect(asked).toEqual(['sam'])
  await show(inbox({ important: [row('sam', '2026-12-21T09:30:00+00:00')] }))
  expect(asked).toEqual(['sam', 'sam'])
})

it('goes on past one that can’t be read, and stops when Harbour can’t be reached', async () => {
  const { qc } = page()
  qc.setQueryData(KEY, inbox({ important: [row('a'), row('b'), row('c')] }))
  vi.mocked(api.threadAhead).mockImplementation(async (id) => {
    asked.push(id)
    if (id === 'b') noteReached(false)
    throw new Error('no')
  })
  await readAhead(qc)
  expect(asked).toEqual(['a', 'b'])
})

it('lets go of emails that left the inbox a week ago', async () => {
  const { qc } = page()
  const kept = (id: string, days: number) => qc.setQueryData(threadKey(id), email(id), { updatedAt: Date.now() - days * 24 * 3600_000 })
  kept('here', 20)
  kept('archived', 2)
  kept('long gone', 8)
  qc.setQueryData(KEY, inbox({ important: [row('here')] }))
  await readAhead(qc)
  expect(['here', 'archived', 'long gone'].map((id) => !!qc.getQueryData(threadKey(id)))).toEqual([true, true, false])
})

it('asks again for one opened while it is being read ahead, as reading ahead gives way to everything', async () => {
  const { qc, wrapper } = page()
  qc.setQueryData(KEY, inbox({ important: [row('sam'), row('alex')] }))
  vi.mocked(api.threadAhead).mockImplementation((id) => (asked.push(id), id === 'sam' ? new Promise(() => undefined) : Promise.resolve(email(id))))
  const opened = vi.spyOn(api, 'thread').mockImplementation(async (id) => email(id))
  void readAhead(qc)
  await pass()
  const { result } = renderHook(
    () => {
      const q = useQuery({ queryKey: threadKey('sam'), queryFn: () => api.thread('sam') })
      useOpened('sam')
      return q
    },
    { wrapper },
  )
  await pass()
  expect(result.current.data).toEqual(email('sam'))
  expect(opened).toHaveBeenCalledTimes(1)
  // And reading ahead goes on to the next.
  expect(asked).toEqual(['sam', 'alex'])
})
