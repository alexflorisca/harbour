// @vitest-environment happy-dom
import { act, renderHook, waitFor } from '@testing-library/react'
import { beforeEach, expect, test, vi } from 'vitest'
import { api, type Task } from '../../api'
import { later, page } from '../../testing/hooks'
import { MOST_SENT, useTasks } from './useTasks'

const task = (id: string, list: string | null) => ({ id, text: id, list }) as Task
const ids = (tasks?: Task[]) => tasks?.map((t) => t.id)
const show = (list: string | null) => renderHook(({ list }) => useTasks('open', list), { wrapper: page().wrapper, initialProps: { list } })

beforeEach(() => vi.restoreAllMocks())

test('a list is picked out of all the tasks at once, whatever its capitals', async () => {
  const get = vi.spyOn(api, 'tasks').mockResolvedValue([task('a', 'Boat'), task('b', null), task('c', 'Garden')])
  const { result, rerender } = show(null)
  await waitFor(() => expect(ids(result.current.data)).toEqual(['a', 'b', 'c']))
  rerender({ list: 'boat' })
  expect(ids(result.current.data)).toEqual(['a'])
  // Those on other lists are still known, so what was ticked there stays gone.
  expect(ids(result.current.loaded)).toEqual(['a', 'b', 'c'])
  expect(get).toHaveBeenCalledTimes(1)
})

test('with more tasks than are sent together, a list is asked for by itself and what is known shows meanwhile', async () => {
  const own = later<Task[]>()
  const all = Array.from({ length: MOST_SENT }, (_, i) => task(`${i}`, i ? null : 'Boat'))
  vi.spyOn(api, 'tasks').mockImplementation((_done, list) => (list ? own.promise : Promise.resolve(all)))
  const { result, rerender } = show(null)
  await waitFor(() => expect(result.current.data).toHaveLength(MOST_SENT))
  rerender({ list: 'Boat' })
  expect(ids(result.current.data)).toEqual(['0'])
  await act(async () => own.resolve([task('0', 'Boat'), task('older', 'Boat')]))
  await waitFor(() => expect(ids(result.current.data)).toEqual(['0', 'older']))
})
