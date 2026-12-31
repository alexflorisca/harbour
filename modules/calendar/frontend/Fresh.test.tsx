// @vitest-environment happy-dom
import { cleanup, render } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api as app, type Capabilities } from '@/api'
import { page, pass } from '@/testing/hooks'
import { api, type Days } from './api'
import { Fresh } from './Fresh'

let version: string
beforeEach(() => {
  vi.useFakeTimers()
  version = '1'
  vi.spyOn(api, 'version').mockImplementation(async () => ({ version }))
  vi.spyOn(api, 'days').mockImplementation(async () => ({ version, connected: true, days: [] }) as Days)
  vi.spyOn(api, 'trips').mockResolvedValue([])
  vi.spyOn(app, 'calendarToday').mockImplementation(async () => ({ version, connected: true, events: [] }))
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const connected = (yes: boolean) => vi.spyOn(app, 'capabilities').mockResolvedValue({ calendar_connected: yes } as Capabilities)

it('hears of a change within half a minute, on any page, and reads the days again', async () => {
  connected(true)
  render(<Fresh />, { wrapper: page().wrapper })
  await pass()
  await pass(31_000)
  expect(api.days).not.toHaveBeenCalled()
  version = '2'
  await pass(31_000)
  expect(api.days).toHaveBeenCalledTimes(2)
  await pass(31_000)
  expect(api.days).toHaveBeenCalledTimes(2)
})

it('asks nothing without Google Calendar', async () => {
  connected(false)
  render(<Fresh />, { wrapper: page().wrapper })
  await pass(60_000)
  expect(api.version).not.toHaveBeenCalled()
})
