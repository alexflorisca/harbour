import { useCachedPromise } from '@raycast/utils'
import type { TaskChanges } from '../parts/pieces'
import { api } from './harbour'

/** The open tasks and the lists they are on, kept from the last time so they show at once. */
export function useTasks() {
  const tasks = useCachedPromise(api.tasks, [], { keepPreviousData: true })
  const lists = useCachedPromise(api.lists, [], { keepPreviousData: true })
  const reload = () => {
    void tasks.revalidate()
    void lists.revalidate()
  }
  const changes: TaskChanges = {
    change: (work, as) => tasks.mutate(work(), { optimisticUpdate: (all) => as(all ?? []) }),
    reload,
  }
  return {
    tasks: tasks.data,
    lists: lists.data ?? [],
    error: tasks.data ? undefined : tasks.error,
    isLoading: tasks.isLoading,
    changes,
  }
}
