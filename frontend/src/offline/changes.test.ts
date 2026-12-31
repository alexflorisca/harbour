// @vitest-environment happy-dom
import { QueryClient } from '@tanstack/react-query'
import { describe, expect, it } from 'vitest'
import type { Item, ListResult, Task } from '../api'
import { nextDue, noteChanged, noteCreated, noteTrashed, taskAdded, taskChanged, taskDeleted, taskUnticked, whenNow } from './changes'

const client = () => {
  const qc = new QueryClient()
  qc.setQueryData(['tasks', 'open', null], [])
  qc.setQueryData(['tasks', 'done', null], [])
  return qc
}
const open = (qc: QueryClient) => qc.getQueryData<Task[]>(['tasks', 'open', null])!
const rows = (qc: QueryClient, params: object) => qc.getQueryData<ListResult>(['items', params])!.items.map((i) => i.title)

describe('nextDue', () => {
  it.each([
    ['2026-12-01', '1w', '2026-12-22', '2026-12-29'],
    ['2026-12-20', '3d', '2026-12-22', '2026-12-23'],
    ['2026-12-25', 'wd', '2026-12-22', '2026-12-28'],
    ['2026-01-31', '1m', '2026-01-31', '2026-02-28'],
    // The 31st comes back after a short month.
    ['2026-01-31', '1m', '2026-02-28', '2026-03-31'],
    ['2024-02-29', '1y', '2024-02-29', '2025-02-28'],
  ])('%s every %s, after %s', (due, repeat, after, next) => expect(nextDue(due, repeat, after)).toBe(next))
})

describe('tasks', () => {
  it('sends the date a task was written for, not the words', () => {
    expect(whenNow({ text: 'Call the bank tomorrow at 3pm', quick: true })).toEqual({
      due: expect.stringMatching(/^\d{4}-\d\d-\d\d$/),
      time: '15:00',
    })
    expect(whenNow({ text: 'Call the bank tomorrow' })).toEqual({ due: undefined, time: undefined })
  })

  it('keeps a time only while there is a day for it', () => {
    const qc = client()
    taskAdded(qc, 'a', { text: 'Milk' })
    expect(taskChanged(qc, 'a', { time: '15:00' })).toMatchObject({ time: '15:00', due: expect.any(String) })
    expect(taskChanged(qc, 'a', { due: null })).toMatchObject({ time: null, due: null })
  })

  it('adds, ticks and deletes', () => {
    const qc = client()
    taskAdded(qc, 'a', { text: 'Milk' })
    taskAdded(qc, 'b', { text: 'Bins', due: '2020-01-01', repeat: '1w' })
    expect(open(qc).map((t) => t.text)).toEqual(['Bins', 'Milk'])
    taskChanged(qc, 'a', { done: true })
    taskChanged(qc, 'b', { done: true })
    expect(open(qc).map((t) => t.text)).toEqual(['Bins'])
    expect(open(qc)[0].due! > '2020-01-01').toBe(true)
    expect(qc.getQueryData<Task[]>(['tasks', 'done', null])!.map((t) => t.text)).toEqual(['Milk'])
    taskDeleted(qc, 'b')
    expect(open(qc)).toEqual([])
  })
})

describe('moving a task to another list with no connection', () => {
  it('takes what is under it along', () => {
    const qc = client()
    taskAdded(qc, 'a', { text: 'Fence', list: 'Personal' })
    taskAdded(qc, 'sub', { text: 'Paint', parent_id: 'a', list: 'Personal' })
    taskAdded(qc, 'b', { text: 'Bins', list: 'Personal' })
    taskChanged(qc, 'a', { list: 'House' })
    expect(Object.fromEntries(open(qc).map((t) => [t.text, t.list]))).toEqual({ Fence: 'House', Paint: 'House', Bins: 'Personal' })
  })
})

describe('taking back a tick with no connection', () => {
  it('reopens the task and what it finished, and puts a repeating one back on its date', () => {
    const qc = client()
    taskAdded(qc, 'a', { text: 'Fence' })
    taskAdded(qc, 'sub', { text: 'Paint', parent_id: 'a' })
    taskAdded(qc, 'b', { text: 'Bins', due: '2020-01-01', repeat: '1w' })
    taskChanged(qc, 'a', { done: true })
    taskChanged(qc, 'b', { done: true })
    taskUnticked(qc, 'a', null)
    taskUnticked(qc, 'b', '2020-01-01')
    expect(open(qc).map((t) => [t.text, t.due])).toEqual(
      expect.arrayContaining([
        ['Fence', null],
        ['Paint', null],
        ['Bins', '2020-01-01'],
      ]),
    )
    expect(qc.getQueryData<Task[]>(['tasks', 'done', null])).toEqual([])
  })
})

describe('notes', () => {
  it('shows a new note in the lists it belongs to', () => {
    const qc = client()
    const lists = [{}, { notebook_id: 'work' }, { notebook_id: 'home' }]
    for (const p of lists) qc.setQueryData(['items', p], { items: [], hits: [] })
    noteCreated(qc, 'n', { title: 'Plan', notebook_id: 'work' })
    expect(lists.map((p) => rows(qc, p))).toEqual([['Plan'], ['Plan'], []])
    noteChanged(qc, 'n', { notebook_id: 'home', body_html: '<p>One</p><p>Two</p>' })
    expect(lists.map((p) => rows(qc, p))).toEqual([['Plan'], [], ['Plan']])
    expect(qc.getQueryData<Item>(['item', 'n'])!.body_text).toBe('One\nTwo')
    noteTrashed(qc, 'n')
    expect(lists.map((p) => rows(qc, p))).toEqual([[], [], []])
  })
})
