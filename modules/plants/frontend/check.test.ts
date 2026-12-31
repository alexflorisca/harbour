import { describe, expect, it } from 'vitest'
import { checkLabel } from './check'

describe('checkLabel', () => {
  const today = new Date(2026, 11, 18)
  it('never calls a check late', () => {
    expect(checkLabel('2026-12-10', today)).toBe('Check today')
    expect(checkLabel('2026-12-18', today)).toBe('Check today')
  })
  it('names the day soon and the date later', () => {
    expect(checkLabel('2026-12-19', today)).toBe('Check tomorrow')
    expect(checkLabel('2026-12-22', today)).toBe('Check Tue')
    expect(checkLabel('2027-01-03', today)).toBe('Check 3 Jan')
    expect(checkLabel(null, today)).toBeNull()
  })
})
