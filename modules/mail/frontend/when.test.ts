import { expect, it } from 'vitest'
import { laterChoices, nudgeChoices, onDay, shortWhen, whenWords } from './when'

// A Thursday.
const thursday = (hours: number, minutes = 0) => new Date(2027, 0, 7, hours, minutes)
const labels = (now: Date) => laterChoices(now).map((c) => `${c.label}, ${shortWhen(c.at, now)}`)

it('offers moments still to come', () => {
  expect(labels(thursday(10))).toEqual(['This evening, Thu 18:00', 'Tomorrow morning, Fri 08:00', 'Monday morning, Mon 08:00'])
  // Too late for this evening to be later.
  expect(labels(thursday(17, 30))).toEqual(['Tomorrow morning, Fri 08:00', 'Monday morning, Mon 08:00'])
})

it('says Monday once on a Sunday, and means the next one on a Monday', () => {
  expect(labels(new Date(2027, 0, 10, 20))).toEqual(['Tomorrow morning, Mon 08:00'])
  expect(labels(new Date(2027, 0, 11, 20))).toEqual(['Tomorrow morning, Tue 08:00', 'Next Monday, 18 Jan 08:00'])
})

it('keeps to eight in the morning when the clocks change', () => {
  const now = new Date(2027, 2, 27, 12)
  expect(nudgeChoices(now).map((c) => c.at.getHours())).toEqual([8, 8, 8])
})

it('takes a picked day as its morning, or today as this evening', () => {
  expect(onDay('2027-01-09', thursday(10))).toEqual(new Date(2027, 0, 9, 8))
  expect(onDay('2027-01-07', thursday(10))).toEqual(thursday(18))
  expect(onDay('2027-01-07', thursday(19))).toBeNull()
  expect(onDay('2027-01-06', thursday(10))).toBeNull()
})

it('says when in words', () => {
  const words = (d: Date) => whenWords(d.toISOString(), thursday(10))
  expect(words(thursday(18))).toBe('today at 18:00')
  expect(words(new Date(2027, 0, 8, 8))).toBe('tomorrow at 08:00')
  expect(words(new Date(2027, 0, 11, 8))).toBe('on Monday at 08:00')
  expect(words(new Date(2027, 0, 14, 8))).toMatch(/^on 14 January.* at 08:00$/)
})
