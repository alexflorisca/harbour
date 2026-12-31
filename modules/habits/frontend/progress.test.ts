import { describe, expect, it } from 'vitest'
import type { Habit } from './api'
import { weeksOf } from './progress'

// A Thursday; its week starts on Monday the 15th.
const today = '2026-06-18'
const habit = (h: Partial<Habit> = {}): Habit => ({
  id: 'a',
  name: 'Stretch',
  cue: '',
  time: 'any',
  per_week: 2,
  created_at: '2026-06-03',
  started: '2026-06-03',
  days: [],
  total: 0,
  ...h,
})
const weeks = (h: Habit) => weeksOf(h, today).map((w) => [w.from, w.done, w.level])

describe('weeksOf', () => {
  it('goes from the week it was started to this one, empty weeks too', () => {
    expect(weeks(habit({ days: ['2026-06-03', '2026-06-15', '2026-06-16', '2026-06-17'] }))).toEqual([
      ['2026-06-01', 1, 2],
      ['2026-06-08', 0, 0],
      ['2026-06-15', 3, 4],
    ])
  })

  it('takes the weeks the server counted together with the days it sent', () => {
    expect(weeks(habit({ earlier: { '2026-06-01': 2, '2026-06-08': 1 }, days: ['2026-06-14', '2026-06-15'] }))).toEqual([
      ['2026-06-01', 2, 4],
      ['2026-06-08', 2, 4],
      ['2026-06-15', 1, 2],
    ])
  })

  it('counts a day partly done for its share', () => {
    const h = habit({ started: today, time: 'morning,evening', parts: { '2026-06-15': ['morning'] } })
    expect(weeks(h)).toEqual([['2026-06-15', 0.5, 1]])
  })

  it('is only at its darkest once the aim is met', () => {
    const days = ['2026-06-15', '2026-06-16', '2026-06-17', '2026-06-18', '2026-06-19', '2026-06-20', '2026-06-21']
    const levels = days.map((_, i) => weeksOf(habit({ started: days[0], per_week: 7, days: days.slice(0, i + 1) }), today)[0].level)
    expect(levels).toEqual([1, 1, 2, 2, 3, 3, 4])
  })
})
