import { expect, it } from 'vitest'
import { saysYear } from './year'

const on = (day: string) => new Date(`${day}T12:00`)

it('leaves the year out for this year, and across New Year while the date is near', () => {
  expect(saysYear(on('2027-11-30'), on('2027-01-02'))).toBe(false)
  expect(saysYear(on('2026-12-30'), on('2027-01-02'))).toBe(false)
  expect(saysYear(on('2027-01-14'), on('2026-12-31'))).toBe(false)
})

it('says it once the date could be taken for another', () => {
  expect(saysYear(on('2026-03-01'), on('2027-01-02'))).toBe(true)
  expect(saysYear(on('2027-10-01'), on('2026-12-31'))).toBe(true)
})
