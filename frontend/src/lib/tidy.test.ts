import { QueryClient, QueryObserver } from '@tanstack/react-query'
import { expect, it, vi } from 'vitest'
import { dropFromTidy } from './tidy'

const items = (...ids: string[]) => ids.map((id) => ({ id }))

it('takes a trashed note off every list on Tidy up at once', () => {
  const qc = new QueryClient()
  qc.setQueryData(['unfiled'], [{ item: { id: 'a' } }, { item: { id: 'b' } }])
  qc.setQueryData(
    ['unfiled', 'groups'],
    [
      { name: 'Boat', items: items('a', 'b', 'c', 'd') },
      { name: 'Garden', items: items('a', 'e', 'f') },
    ],
  )
  qc.setQueryData(
    ['duplicates'],
    [
      { match: 'same', items: items('a', 'g') },
      { match: 'same', items: items('a', 'h', 'i') },
      { match: 'same', items: items('j', 'k') },
    ],
  )

  dropFromTidy(qc, ['a'])

  expect(qc.getQueryData(['unfiled'])).toEqual([{ item: { id: 'b' } }])
  // Groups left with too few to suggest go altogether.
  expect(qc.getQueryData(['unfiled', 'groups'])).toEqual([{ name: 'Boat', items: items('b', 'c', 'd') }])
  expect(qc.getQueryData(['duplicates'])).toEqual([
    { match: 'same', items: items('h', 'i') },
    { match: 'same', items: items('j', 'k') },
  ])
})

it('doesn’t let an answer asked for before the trash bring the note back', async () => {
  const qc = new QueryClient()
  const answers: ((rows: unknown) => void)[] = []
  const queryFn = vi.fn(() => new Promise((r) => answers.push(r)))
  const stop = new QueryObserver(qc, { queryKey: ['unfiled'], queryFn }).subscribe(() => {})

  dropFromTidy(qc, ['a'])
  await vi.waitFor(() => expect(queryFn).toHaveBeenCalledTimes(2))
  answers[0]([{ item: { id: 'a' } }, { item: { id: 'b' } }])
  answers[1]([{ item: { id: 'b' } }])

  await vi.waitFor(() => expect(qc.getQueryData(['unfiled'])).toEqual([{ item: { id: 'b' } }]))
  stop()
})
