import { describe, expect, it } from 'vitest'
import type { Habit } from './api'
import { byTime, cueLine, daysAt, guessTime, tick, timesOf, todayLine, toggleTime } from './times'

const habit = (name: string, cue = '', time: Habit['time'] = '') => ({ id: name, name, cue, time }) as Habit

describe('guessTime', () => {
  it.each([
    ['after my morning coffee', 'Go for a run', 'morning'],
    ['getting out of bed', 'Stretch', 'morning'],
    ['after work', 'Practise piano', 'afternoon'],
    ['before work', 'Walk', 'morning'],
    ['after brushing my teeth', 'Read before bed', 'evening'],
    ['after dinner', 'Morning pages', 'evening'],
    ['', 'Drink water', 'any'],
    ['', 'Network with someone', 'any'],
  ])('%s, %s: %s', (cue, name, time) => expect(guessTime(cue, name)).toBe(time))

  it('gives way to a time that was chosen', () => {
    expect(timesOf(habit('Read before bed', '', 'any'))).toEqual(['any'])
  })
})

it('lists habits in the order of the day', () => {
  const groups = byTime([habit('Read before bed'), habit('Water'), habit('Walk', 'after breakfast'), habit('Stretch', '', 'morning')])
  expect(groups.map((g) => [g.time, g.habits.map((h) => h.name)])).toEqual([
    ['morning', ['Walk', 'Stretch']],
    ['evening', ['Read before bed']],
    ['any', ['Water']],
  ])
})

it('lists a habit under each of its times', () => {
  const groups = byTime([habit('Stretch', '', 'morning,evening'), habit('Read before bed')])
  expect(groups.map((g) => [g.time, g.habits.map((h) => h.name)])).toEqual([
    ['morning', ['Stretch']],
    ['evening', ['Stretch', 'Read before bed']],
  ])
})

it('counts a day once every time is ticked', () => {
  const none: Habit = { ...habit('Stretch', '', 'morning,evening'), days: [], parts: {}, total: 0 }
  const morning = tick(none, '2026-12-10', 'morning', true)
  expect([morning.days, daysAt(morning, 'morning'), daysAt(morning, 'evening'), morning.total]).toEqual([[], ['2026-12-10'], [], 0])
  const both = tick(morning, '2026-12-10', 'evening', true)
  expect([both.days, both.parts, both.total]).toEqual([['2026-12-10'], {}, 1])
  const evening = tick(both, '2026-12-10', 'morning', false)
  expect([evening.days, evening.parts, evening.total]).toEqual([[], { '2026-12-10': ['evening'] }, 0])
  expect(tick(evening, '2026-12-10', 'evening', false)).toEqual(none)
})

it('ticks a habit saved on the device before there could be several times', () => {
  const old = { ...habit('Walk'), days: ['2026-12-09'], total: 1 }
  const done = tick(old, '2026-12-10', 'any', true)
  expect([done.days, done.total]).toEqual([['2026-12-09', '2026-12-10'], 2])
  expect(tick(done, '2026-12-10', 'any', false).days).toEqual(['2026-12-09'])
})

it('adds times up, with any time standing alone', () => {
  expect(toggleTime(['evening'], 'morning')).toEqual(['morning', 'evening'])
  expect(toggleTime(['morning', 'evening'], 'morning')).toEqual(['evening'])
  expect(toggleTime(['evening'], 'evening')).toEqual(['any'])
  expect(toggleTime(['any'], 'afternoon')).toEqual(['afternoon'])
  expect(toggleTime(['morning', 'evening'], 'any')).toEqual(['any'])
})

it('says what is left today', () => {
  const [a, b, c] = [habit('Run'), habit('Read'), habit('Piano')]
  expect(todayLine([a, b, c], [a, b, c])).toBe('3 habits for today.')
  expect(todayLine([a, b, c], [a, b])).toBe('2 left today.')
  expect(todayLine([a, b, c], [a])).toBe('Just “Run” left today.')
  expect(todayLine([a], [a])).toBe('One habit for today.')
  expect(todayLine([a], [])).toBe('All done for today.')
  // Run has two times.
  expect(todayLine([a, a, b], [a, a, b])).toBe('2 habits for today.')
  expect(todayLine([a, a, b], [a, b])).toBe('2 left today.')
})

it.each([
  ['my morning coffee', 'After my morning coffee'],
  ['after work', 'After work'],
  ['when the kettle is on', 'When the kettle is on'],
  ['with each meal', 'With each meal'],
])('reads a cue as a sentence: %s', (cue, said) => expect(cueLine(cue)).toBe(said))
