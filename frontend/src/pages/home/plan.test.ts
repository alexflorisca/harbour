import { describe, expect, it } from 'vitest'
import type { CalendarEvent, Task } from '../../api'
import type { TodayEntry } from '../../components/MostImportant'
import cases from '../../../../backend/tests/day_plans.json'
import { callForNow, fitLine, moveOthersLabel, planDay, room, shownOf, type Effort } from './plan'

type Entry = Effort & { id: string }
const DAY = '2026-12-02'
const small = (...ids: string[]): Entry[] => ids.map((id) => ({ id, minutes: 30, due: DAY }))
const ids = (entries: Entry[]) => entries.map((e) => e.id)
const plan = (entries: Entry[], now: string, chose = false) => planDay(entries, (e) => e, [], new Date(`${DAY}T${now}`), DAY, chose)

describe('what fits today', () => {
  // The Today widget has the same rules: these also run in backend/tests/test_day_plan.py.
  it.each(cases)('$about', ({ now, events, room: expected, entries, today, others }) => {
    const day = now.slice(0, 10)
    const busy = events.map(([a, b]) => ({ start: `${day}T${a}:00`, end: `${day}T${b}:00`, all_day: false }))
    busy.push({ start: day, end: day, all_day: true })
    expect(room(busy, new Date(now))).toBe(expected)
    const got = planDay(
      entries.map((e) => ({ due: day, ...e }) as Entry),
      (e) => e,
      busy,
      new Date(now),
      day,
    )
    expect(got && ids(got.order.slice(0, got.today))).toEqual(today)
    if (got) expect(ids(got.others)).toEqual(others)
  })

  it('leaves an order the person chose alone, and counts from its top', () => {
    const entries = [...small('a', 'b'), { id: 'big', minutes: 90, due: DAY }, ...small('c'), { ...small('bins')[0], repeat: '1w' }]
    const got = plan(entries, '16:00', true)!
    expect(ids(got.order)).toEqual(['a', 'b', 'big', 'c', 'bins'])
    expect([got.today, ids(got.others)]).toEqual([3, ['c']])
    expect(moveOthersLabel(got)).toBe('Move 1 of the others to tomorrow')
  })

  it('says what it did, and only what is true', () => {
    const evening = plan(small('a', 'b', 'c', 'd'), '19:00')!
    expect(fitLine(evening, true)).toBe('These 2 fit around your calendar.')
    expect(fitLine(evening, false)).toBe('These 2 fit in what’s left of the day.')
    expect(moveOthersLabel(evening)).toBe('Move the other 2 to tomorrow')
    expect(fitLine(plan(small('a', 'b', 'c', 'd'), '22:00')!, false)).toBe('There isn’t much room left today.')
    // With more that belongs to today than Home shows, it's a list like any other.
    const chores = plan([...small('1', '2', '3', '4', '5', '6').map((e) => ({ ...e, repeat: '1d' })), ...small('a')], '19:00')!
    expect([shownOf(chores), fitLine(chores, true), moveOthersLabel(chores)]).toEqual([3, null, 'Move 1 of the others to tomorrow'])
  })
})

describe('a call in a gap', () => {
  const entry = (text: string, more: Partial<Task> = {}): TodayEntry => ({ kind: 'task', task: { text, minutes: 15, ...more } as Task })
  const calls = [entry('Buy tea'), entry('Call Sam at 4', { call: true, time: '16:00' }), entry('Call the plumber', { call: true })]
  const events = [{ start: `${DAY}T11:00:00`, end: `${DAY}T12:00:00` }] as CalendarEvent[]
  const at = (time: string) => callForNow(calls, events, new Date(`${DAY}T${time}`))?.text

  it('comes up when there is time before the next event', () => {
    expect(at('10:15')).toBe('Call the plumber')
  })
  it('doesn’t when it would be a rush, an hour nobody answers, during an event, or with nothing to come', () => {
    expect([at('10:45'), at('08:30'), at('11:30')]).toEqual([undefined, undefined, undefined])
    expect(callForNow(calls, [], new Date(`${DAY}T10:15`))).toBeNull()
  })
})
