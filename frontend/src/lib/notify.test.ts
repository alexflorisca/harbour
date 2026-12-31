import { describe, expect, it } from 'vitest'
import type { Task } from '../api'
import { alertOf, changedHere, wording } from './notify'

const task = (id: string, more: Partial<Task> = {}) =>
  ({ id, text: id, due: '2026-12-08', time: '15:00', list: null, done: false, ...more }) as Task

describe('alerts on this phone', () => {
  it('follow what was changed with no connection', () => {
    const [ticked, moved, same] = ['ticked', 'moved', 'same'].map((id) => alertOf(task(id))!)
    const { unsent, skip } = changedHere(
      [ticked, moved, same],
      [task('moved', { time: '16:00' }), task('same'), task('new'), task('dateless', { due: null, time: null })],
      [task('ticked', { done: true })],
    )
    expect(unsent.map((a) => a.key)).toEqual(['task:moved:2026-12-08T16:00', 'task:new:2026-12-08T15:00'])
    expect(skip).toEqual([ticked.key, moved.key])
  })

  it('keep one for a task this phone hasn’t heard of', () => {
    expect(changedHere([alertOf(task('from the Mac'))!], [], []).skip).toEqual([])
  })

  it('say the time by the phone’s own clock', () => {
    const starts = new Date(2026, 11, 8, 14, 5).toISOString()
    expect(wording({ ...alertOf(task('a'))!, text: 'Starts at {time}.', starts })).toMatch(/^Starts at (14:05|02:05 PM)\.$/)
  })
})
