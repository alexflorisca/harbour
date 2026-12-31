import { describe, expect, it } from 'vitest'
import type { Habit } from './api'
import { wholeTime } from './progress'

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
const bars = (h: Habit) => wholeTime(h, today).stretches.map((s) => [s.from, s.done, s.full])

describe('wholeTime', () => {
  it('goes from the week it was started to this one, empty weeks too', () => {
    expect(bars(habit({ days: ['2026-06-03', '2026-06-15', '2026-06-16', '2026-06-17'] }))).toEqual([
      ['2026-06-01', 1, 0.5],
      ['2026-06-08', 0, 0],
      ['2026-06-15', 3, 1],
    ])
  })

  it('takes the weeks the server counted together with the days it sent', () => {
    expect(bars(habit({ earlier: { '2026-06-01': 2, '2026-06-08': 1 }, days: ['2026-06-14', '2026-06-15'] }))).toEqual([
      ['2026-06-01', 2, 1],
      ['2026-06-08', 2, 1],
      ['2026-06-15', 1, 0.5],
    ])
  })

  it('counts a day partly done for its share', () => {
    const h = habit({ started: today, time: 'morning,evening', parts: { '2026-06-15': ['morning'] } })
    expect(bars(h)).toEqual([['2026-06-15', 0.5, 0.25]])
  })

  it('goes by month after a year, where a busy week doesn’t hide an empty one', () => {
    const year = habit({ started: '2025-06-23' })
    expect([wholeTime(year, today).by, wholeTime(year, today).stretches.length]).toEqual(['week', 52])

    const { by, stretches } = wholeTime({ ...year, started: '2025-06-16', earlier: { '2025-07-07': 7 } }, today)
    expect([by, stretches.length]).toEqual(['month', 13])
    // July 2025 has four Mondays.
    expect(stretches[1]).toEqual({ from: '2025-07-07', done: 7, aim: 8, full: 0.25 })
  })
})
