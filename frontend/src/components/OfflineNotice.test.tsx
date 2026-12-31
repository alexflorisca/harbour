// @vitest-environment happy-dom
import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { api } from '../api'
import { useKnocking } from '../lib/knocking'
import { noteReached, PATIENCE_MS, watchReach } from '../lib/reach'
import { page, pass } from '../testing/hooks'
import OfflineNotice from './OfflineNotice'

let up = true
let knocks = 0
let visible = 'visible'
const look = (state: string) => {
  visible = state
  act(() => void document.dispatchEvent(new Event('visibilitychange')))
}
const notice = () => screen.queryByRole('status')

function App() {
  useKnocking()
  return <OfflineNotice />
}

watchReach()
beforeEach(() => {
  vi.useFakeTimers()
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visible as DocumentVisibilityState)
  vi.stubGlobal('fetch', async () => {
    knocks++
    if (!up) throw new TypeError('Failed to fetch')
    return Response.json({})
  })
  up = true
  knocks = 0
  visible = 'visible'
  noteReached(true)
  render(<App />, { wrapper: page().wrapper })
})
afterEach(() => {
  cleanup()
  noteReached(true)
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

/** Something the app asks for, which finds nobody there. */
const lose = async () => {
  up = false
  await act(async () => void (await api.capabilities().catch(() => {})))
}

test('a connection back within a few seconds is never mentioned', async () => {
  await lose()
  await pass(4_000)
  expect(notice()).toBeNull()
  expect(knocks).toBeGreaterThan(3)
  up = true
  await pass(2_500)
  const soFar = knocks
  await pass(60_000)
  expect(notice()).toBeNull()
  expect(knocks).toBe(soFar) // it answered, so nobody knocks any more
})

test('one that stays away is, until it’s back', async () => {
  await lose()
  await pass(PATIENCE_MS - 500)
  expect(notice()).toBeNull()
  await pass(1_000)
  expect(notice()?.textContent).toBe('Can’t reach Harbour')
  up = true
  await pass(5_500)
  expect(notice()).toBeNull()
})

test('coming back to the app starts the wait again, and knocks at once', async () => {
  await lose()
  look('hidden')
  await pass(1_000)
  knocks = 0
  await pass(60_000)
  expect(knocks).toBe(0)
  look('visible')
  await pass(1_000)
  expect(knocks).toBeGreaterThan(0)
  expect(notice()).toBeNull()
  await pass(PATIENCE_MS)
  expect(notice()).not.toBeNull()
})
