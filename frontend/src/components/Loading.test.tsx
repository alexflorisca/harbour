// @vitest-environment happy-dom
import { act, render } from '@testing-library/react'
import { renderToStaticMarkup } from 'react-dom/server'
import { expect, test, vi } from 'vitest'
import { ApiError } from '../api/client'
import { noteReached, PATIENCE_MS } from '../lib/reach'
import Loading from './Loading'

const asked = { isLoading: false, isPending: false, isFetching: false, isError: false, error: null, fetchStatus: 'idle', refetch: () => {} }
const shows = (query: Partial<Parameters<typeof Loading>[0]['query']>) =>
  renderToStaticMarkup(<Loading query={{ ...asked, ...query }} what="your habits" />)

test('a page that couldn’t load says so, and offers another go', () => {
  const html = shows({ isError: true, error: new ApiError(500, 'Internal error') })
  expect(html).toContain('Couldn’t load your habits.')
  expect(html).toContain('Try again')
  expect(html).not.toContain('Internal error')
})

test('the server’s own reason is passed on', () => {
  expect(shows({ isError: true, error: new ApiError(409, 'Reconnect Google first.') })).toContain('Reconnect Google first.')
})

test('what’s already here stays, whatever happened to the latest try', () => {
  expect(shows({ data: [], isError: true, error: new Error('x') })).toBe('')
})

test('with no connection it waits rather than fails, and says so once that has lasted', () => {
  vi.useFakeTimers()
  const { container } = render(<Loading query={{ ...asked, isPending: true, fetchStatus: 'paused' }} what="your habits" />)
  act(() => noteReached(false))
  expect(container.innerHTML).not.toBe('')
  expect(container.textContent).toBe('')
  act(() => void vi.advanceTimersByTime(PATIENCE_MS))
  expect(container.textContent).toContain('back online')
  noteReached(true)
  vi.useRealTimers()
})
