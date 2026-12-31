// @vitest-environment happy-dom
import { act, createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, expect, test, vi } from 'vitest'
import { useToday } from './today'

afterEach(() => vi.useRealTimers())

function Day() {
  return createElement('span', null, useToday())
}

test('a page left open past midnight moves on to the new day', async () => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  vi.useFakeTimers()
  vi.setSystemTime(new Date(2026, 11, 19, 23, 59, 50))
  const el = document.createElement('div')
  const root = createRoot(el)
  await act(async () => root.render(createElement(Day)))
  expect(el.textContent).toBe('2026-12-19')
  await act(async () => vi.advanceTimersByTime(15_000))
  expect(el.textContent).toBe('2026-12-20')

  // A phone's timers sleep while it is put away; coming back into view catches up.
  vi.setSystemTime(new Date(2026, 11, 22, 8, 0))
  await act(async () => document.dispatchEvent(new Event('visibilitychange')))
  expect(el.textContent).toBe('2026-12-22')
  await act(async () => root.unmount())
})
