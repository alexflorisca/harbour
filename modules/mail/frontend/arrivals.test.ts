import { QueryClient } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { api } from './api'
import { KEY } from './archive'
import { follow } from './arrivals'

beforeEach(() => void vi.useFakeTimers())
afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

test('the inbox is read again only when it has changed, and nothing is asked once the page is left', async () => {
  const qc = new QueryClient()
  const read = vi.spyOn(qc, 'invalidateQueries').mockResolvedValue()
  const answers = ['a-1', 'a-1', 'a-2']
  const changed = vi.spyOn(api, 'changed').mockImplementation(async () => ({ version: answers.shift() ?? 'a-2' }))
  const page = new AbortController()
  const following = follow(qc, 'a-1', page.signal)

  await vi.advanceTimersByTimeAsync(700)
  expect(changed).toHaveBeenCalledTimes(2)
  expect(read).not.toHaveBeenCalled()
  await vi.advanceTimersByTimeAsync(500)
  expect(read).toHaveBeenCalledExactlyOnceWith({ queryKey: KEY, exact: true })

  page.abort()
  await following
  const asked = changed.mock.calls.length
  await vi.advanceTimersByTimeAsync(60_000)
  expect(changed).toHaveBeenCalledTimes(asked)
})

test('a server that fails is given some seconds', async () => {
  const changed = vi.spyOn(api, 'changed').mockRejectedValue(new Error('500'))
  const page = new AbortController()
  void follow(new QueryClient(), 'a-1', page.signal)
  await vi.advanceTimersByTimeAsync(4_000)
  expect(changed).toHaveBeenCalledTimes(1)
  await vi.advanceTimersByTimeAsync(2_000)
  expect(changed).toHaveBeenCalledTimes(2)
  page.abort()
})
