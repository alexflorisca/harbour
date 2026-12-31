import { expect, it } from 'vitest'
import type { Thread } from './api'
import { byDay, envelopes, whenOf, wrote, endsWords } from './days'

const at = (id: string, when: string) => ({ id, at: when }) as Thread
const now = new Date('2026-12-22T15:00:00')

it('lists first-time writers among everyone else, the latest first', () => {
  const v = {
    granted: true,
    can_act: true,
    important: [at('a', '2026-12-22T09:00:00'), at('b', '2026-12-20T09:00:00')],
    new: [at('c', '2026-12-21T09:00:00')],
  }
  expect(wrote(v).map((t) => t.id)).toEqual(['a', 'c', 'b'])
})

it('groups mail by day for a week, then as earlier', () => {
  const threads = [
    at('a', '2026-12-22T09:00:00'),
    at('b', '2026-12-22T00:05:00'),
    at('c', '2026-12-21T23:55:00'),
    at('d', '2026-12-18T09:00:00'),
    at('e', '2026-12-15T09:00:00'),
    at('f', '2026-11-30T09:00:00'),
  ]
  expect(byDay(threads, now).map((d) => [d.label, d.threads.map((t) => t.id).join('')])).toEqual([
    ['Today', 'ab'],
    ['Yesterday', 'c'],
    ['Friday', 'd'],
    ['Earlier', 'ef'],
  ])
})

it('says a time under a day, and a date under earlier', () => {
  expect(whenOf('2026-12-18T09:05:00', false)).toBe('09:05')
  expect(whenOf('2020-11-30T09:05:00', true)).toBe('30 Nov 2020')
})

it('says until when an offer lasts', () => {
  const now = new Date('2026-12-25T15:00:00')
  const said = ['2026-12-24', '2026-12-25', '2026-12-26', '2026-12-28', '2027-01-04'].map((d) => endsWords(d, now))
  expect(said).toEqual(['Ended 24 Dec', 'Ends today', 'Ends tomorrow', 'Ends Monday', 'Ends 4 Jan'])
})

it('fills the letterbox with the inbox, of every kind, and empties it only at none', () => {
  const some = (n: number) => Array.from({ length: n }, (_, i) => at(`${i}`, '2026-12-22T09:00:00'))
  const letters = (n: number) => envelopes({ granted: true, can_act: true, feed: some(n) })
  expect([0, 1, 2, 3, 6, 12, 25, 400].map(letters)).toEqual([0, 1, 1, 2, 3, 4, 5, 5])
  expect(
    envelopes({ granted: true, can_act: true, later: some(1), important: some(1), new: some(1), promo: some(1), paper: some(2) }),
  ).toBe(3)
  // Put off until a day, it isn't in the inbox.
  expect(envelopes({ granted: true, can_act: true, away: some(9) })).toBe(0)
})
