import type { QueryClient, QueryKey } from '@tanstack/react-query'
import type { DuplicateGroup, ListItem } from '../api'

/** The lists on Tidy up. The server goes through the whole library to make each, which can take seconds. */
const UNFILED = ['unfiled']
const NEW_NOTEBOOKS = ['unfiled', 'groups']
const DUPLICATES = ['duplicates']

/** The fewest items the server suggests a new notebook for (MIN_GROUP in autofile.py). */
const FEWEST_TOGETHER = 3

/** Takes trashed items off Tidy up at once, rather than when the server has worked its lists out again. */
export function dropFromTidy(qc: QueryClient, ids: string[]) {
  const gone = new Set(ids)
  const left = <T extends { items: ListItem[] }>(groups: T[] | undefined, fewest: number) =>
    groups
      ?.map((g) => (g.items.some((i) => gone.has(i.id)) ? { ...g, items: g.items.filter((i) => !gone.has(i.id)) } : g))
      .filter((g) => g.items.length >= fewest)
  qc.setQueryData<{ item: ListItem }[]>(UNFILED, (rows) => rows?.filter((r) => !gone.has(r.item.id)))
  qc.setQueryData<{ name: string; items: ListItem[] }[]>(NEW_NOTEBOOKS, (groups) => left(groups, FEWEST_TOGETHER))
  qc.setQueryData<DuplicateGroup[]>(DUPLICATES, (groups) => left(groups, 2))
  for (const queryKey of [UNFILED, NEW_NOTEBOOKS, DUPLICATES]) void recheck(qc, queryKey)
}

/** An answer already on its way may still hold the trashed items, so it's asked for again. The rest can wait until
 * they're next looked at. */
async function recheck(qc: QueryClient, queryKey: QueryKey) {
  const list = { queryKey, exact: true }
  const asking = qc.isFetching(list) > 0
  // A first answer isn't dropped by asking again, only by cancelling it.
  if (asking) await qc.cancelQueries(list)
  await qc.invalidateQueries({ ...list, refetchType: asking ? 'active' : 'none' })
}

/** After something is put back from the trash, when it may belong on Tidy up again. */
export function refreshTidy(qc: QueryClient) {
  for (const queryKey of [UNFILED, DUPLICATES]) void qc.invalidateQueries({ queryKey })
}
