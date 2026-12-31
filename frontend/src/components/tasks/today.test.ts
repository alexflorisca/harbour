import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { Task } from '../../api'
import { onRail, MOST, todayLine, todaysTasks } from './today'

beforeEach(() => vi.useFakeTimers({ now: new Date(2026, 11, 22, 18) }))
afterEach(() => vi.useRealTimers())

const task = (text: string, more: Partial<Task> = {}) =>
  ({
    id: text,
    text,
    due: null,
    done: false,
    done_at: null,
    parent_id: null,
    priority: 0,
    created_at: '2026-12-01T09:00:00',
    ...more,
  }) as Task

const names = (tasks: ReturnType<typeof todaysTasks>) => tasks.map((l) => `${l.key.split(' ')[1]}${l.done ? ' gone' : ''}`)

it('counts what is due by today and what was done today, and nothing else', () => {
  const open = [
    task('late', { due: '2026-12-18' }),
    task('now', { due: '2026-12-22' }),
    task('tomorrow', { due: '2026-12-23' }),
    task('someday'),
    task('part', { due: '2026-12-22', parent_id: 'now' }),
  ]
  const done = [
    task('early', { done: true, due: '2026-12-29', done_at: '2026-12-22T08:00:00' }),
    task('before', { done: true, done_at: '2026-12-21T08:00:00' }),
  ]
  expect(names(todaysTasks(open, done, 'Shopping'))).toEqual(['early gone', 'late', 'now'])
})

it('keeps a ticked task in its place, also a repeating one that leaves a done copy', () => {
  const [first, middle, last] = ['a', 'b', 'c'].map((text, i) =>
    task(text, { due: '2026-12-22', created_at: `2026-12-0${i + 1}T09:00:00` }),
  )
  const copy = { ...middle, id: 'copy', done: true, done_at: '2026-12-22T18:00:00' }
  const before = todaysTasks([first, middle, last], [], 'Shopping')
  const after = todaysTasks([first, { ...middle, due: '2026-12-29' }, last], [copy], 'Shopping')
  expect(after.map((l) => l.key)).toEqual(before.map((l) => l.key))
  expect(names(after)).toEqual(['a', 'b gone', 'c'])
})

it('keeps the share that is done on a day with too many for the rail', () => {
  const all = Array.from({ length: 60 }, (_, i) => ({ key: `${i}`, done: i < 30 }))
  expect(onRail(all)).toHaveLength(MOST)
  expect(onRail(all).filter((l) => l.done)).toHaveLength(MOST / 2)
  // Only a finished day is all done.
  expect(onRail(all.map((l, i) => ({ ...l, done: i > 0 }))).every((l) => l.done)).toBe(false)
})

it('says the day in a line', () => {
  const some = (done: number, left: number) => [
    ...Array.from({ length: done }, () => ({ key: '', done: true })),
    ...Array.from({ length: left }, () => ({ key: '', done: false })),
  ]
  expect(todayLine([])).toBe('Nothing for today.')
  expect(todayLine(some(0, 1))).toBe('1 task for today.')
  expect(todayLine(some(2, 4))).toBe('4 left for today, 2 done.')
  expect(todayLine(some(3, 0))).toBe('That’s everything for today.')
  const shop = { key: 'shop', done: true, shop: true }
  expect(todayLine([...some(2, 4), shop])).toBe('4 left for today, 2 done. Food shop done.')
  expect(todayLine([...some(0, 2), shop])).toBe('2 tasks for today. Food shop done.')
  expect(todayLine([shop])).toBe('Food shop done.')
})

it('counts a food shop as one thing done, however much was bought', () => {
  const open = [task('now', { due: '2026-12-22' })]
  const at = { done: true, done_at: '2026-12-22T08:00:00' }
  const buy = (n: number, more = {}) => Array.from({ length: n }, (_, i) => task(`food ${i}`, { ...at, list: 'Groceries', ...more }))
  const lines = (done: Task[]) => todayLine(todaysTasks(open, done, 'groceries'))
  const other = task('post', { ...at, list: 'Home' })
  expect(todaysTasks(open, [other, ...buy(30)], 'groceries')).toHaveLength(3)
  expect(lines([other, ...buy(30)])).toBe('1 left for today, 1 done. Food shop done.')
  // Milk on the way home isn't a shop, nor is what was found in the cupboard.
  expect(lines([other, ...buy(2)])).toBe('1 left for today, 1 done.')
  expect(lines(buy(20, { parent_id: 'cupboard' }))).toBe('1 task for today.')
  // Yesterday's shop is over, and something to buy by a day is a task.
  expect(lines(buy(30, { done_at: '2026-12-21T08:00:00' }))).toBe('1 task for today.')
  expect(lines(buy(1, { due: '2026-12-22' }))).toBe('1 left for today, 1 done.')
})
