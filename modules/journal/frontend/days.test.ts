import { expect, test } from 'vitest'
import { byDay, dayName, timeline } from './days'

test('days are named by how near they are', () => {
  expect(dayName('2026-01-01', '2026-01-01')).toBe('Today')
  expect(dayName('2025-12-31', '2026-01-01')).toBe('Yesterday')
  expect(dayName('2025-12-30', '2026-01-01')).toBe('Tuesday 30 December')
  expect(dayName('2025-05-06', '2026-01-01')).toBe('Tuesday 6 May 2025')
  expect(dayName('2026-01-01', '2026-03-05')).toBe('Thursday 1 January')
})

test('entries gather under their days in order', () => {
  const entry = (id: string, day: string) => ({ id, day, text: id, written_at: '' })
  const days = byDay([entry('a', '2026-12-22'), entry('b', '2026-12-22'), entry('c', '2026-12-20')])
  expect(days.map((d) => [d.day, d.entries.map((e) => e.id)])).toEqual([
    ['2026-12-22', ['a', 'b']],
    ['2026-12-20', ['c']],
  ])
})

test('a timeline marks the weeks a pattern showed up in, first and last included', () => {
  // Monday 30 November to Tuesday 22 December: four weeks.
  expect(timeline(['2026-12-06', '2026-12-22'], '2026-12-02', '2026-12-22')).toEqual([true, false, false, true])
})

test('a long timeline goes by month', () => {
  const months = timeline(['2025-01-31', '2026-12-01'], '2025-01-15', '2026-12-22')
  expect(months).toHaveLength(24)
  expect(months.flatMap((on, i) => (on ? [i] : []))).toEqual([0, 23])
})

test('a very long timeline goes by year', () => {
  expect(timeline(['2014-05-01', '2026-12-01'], '2014-03-01', '2026-12-22')).toEqual([true, ...Array(11).fill(false), true])
})
