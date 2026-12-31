import { useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import { api, type Task } from '../../api'

/** The most tasks the server sends at once (`list_tasks` in backend/app/tasks.py). */
export const MOST_SENT = 500

const onList = (tasks: Task[] | undefined, list: string | null) =>
  list ? tasks?.filter((t) => t.list?.toLowerCase() === list.toLowerCase()) : tasks

/**
 * The open or completed tasks, all of them or those on one list. A list is picked out of all the tasks, so going from
 * one list to another shows it at once, as it is now, with nothing to wait for. Only when there are more tasks than the
 * server sends together is a list asked for by itself, and what is known of it shows meanwhile.
 *
 * `loaded` is every task the page has, on the list or not.
 */
export function useTasks(state: 'open' | 'done', list: string | null, refetchInterval: number | false = false) {
  const get = (of?: string) => api.tasks(state === 'done', of)
  const all = useQuery({ queryKey: ['tasks', state, null], queryFn: () => get(), refetchInterval })
  const known = useMemo(() => onList(all.data, list), [all.data, list])
  const cut = !!list && (all.data?.length ?? 0) >= MOST_SENT
  const own = useQuery({
    queryKey: ['tasks', state, list],
    queryFn: () => get(list!),
    enabled: cut,
    refetchInterval,
    placeholderData: known,
  })
  const loaded = useMemo(() => (cut && all.data && own.data ? [...all.data, ...own.data] : all.data), [cut, all.data, own.data])
  return cut ? { query: own, data: own.data ?? known, loaded } : { query: all, data: known, loaded }
}
