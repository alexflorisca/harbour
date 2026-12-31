import { describe, expect, it } from 'vitest'
import type { Habit } from './api'
import { growth } from './Island'
import { tick } from './times'

// A Thursday; its week starts on Monday the 15th.
const today = '2026-06-18'
const habit = (h: Partial<Habit> = {}): Habit => ({
  id: 'a',
  name: 'Stretch',
  cue: '',
  time: 'any',
  per_week: 7,
  created_at: '2026-06-01',
  started: '2026-06-01',
  days: [],
  total: 0,
  ...h,
})

describe('growth', () => {
  it('starts again on Monday, whatever was done the week before', () => {
    const lastWeek = ['2026-06-12', '2026-06-13', '2026-06-14']
    expect(growth(habit({ days: lastWeek }), today)).toBe(0)
    expect(growth(habit({ days: [...lastWeek, '2026-06-15'] }), today)).toBeCloseTo(1 / 7)
    expect(growth(habit({ days: ['2026-06-15'] }), '2026-06-21')).toBeCloseTo(1 / 7)
    expect(growth(habit({ days: ['2026-06-15'] }), '2026-06-22')).toBe(0)
  })

  it('is full once done as often as aimed for, and stays there', () => {
    const days = ['2026-06-15', '2026-06-16', '2026-06-17']
    expect(growth(habit({ per_week: 3, days: days.slice(0, 2) }), today)).toBeCloseTo(2 / 3)
    expect(growth(habit({ per_week: 3, days }), today)).toBe(1)
    expect(growth(habit({ per_week: 2, days }), today)).toBe(1)
  })

  it('grows with each tick of a habit done several times a day, and goes back when one is taken off', () => {
    const none = habit({ time: 'morning,evening' })
    const one = tick(none, today, 'morning', true)
    const both = tick(one, today, 'evening', true)
    expect(growth(one, today)).toBeCloseTo(1 / 14)
    expect(growth(both, today)).toBeCloseTo(1 / 7)
    expect(growth(tick(both, today, 'morning', false), today)).toBeCloseTo(1 / 14)
  })
})
