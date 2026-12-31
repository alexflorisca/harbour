import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { friendlyDate } from './format'

describe('friendlyDate', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date(2026, 11, 20, 15, 0))
  })
  afterEach(() => vi.useRealTimers())

  it('says today and yesterday in words', () => {
    expect(friendlyDate(new Date(2026, 11, 20, 9, 5).toISOString())).toBe('today at 09:05')
    expect(friendlyDate(new Date(2026, 11, 19, 23, 30).toISOString())).toBe('yesterday at 23:30')
  })

  it('leaves the year out until it is another year', () => {
    expect(friendlyDate(new Date(2026, 2, 3, 18, 40).toISOString())).toBe('3 March at 18:40')
    expect(friendlyDate(new Date(2025, 2, 3, 18, 40).toISOString())).toBe('3 March 2025 at 18:40')
  })
})
