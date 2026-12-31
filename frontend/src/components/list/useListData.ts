import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api, type ListItem } from '../../api'
import type { Nav } from '../../lib/nav'
import { useReach } from '../../lib/reach'
import { savedRows } from '../../offline/rows'
import { prefetchItem } from './ItemRow'

/** Rows fetched at a time, and the most a search shows. */
export const LIMIT = 200

/** What the list shows: a Drive folder, or the items the URL asks for with older ones fetched on demand. */
export function useListData(nav: Nav, listKey: string) {
  const qc = useQueryClient()
  const waiting = useReach() !== 'ok'
  const browsing = nav.view === 'drive' && !nav.q
  const folder = useQuery({
    queryKey: ['items', 'drive-folder', nav.folder],
    queryFn: () => api.driveBrowse(nav.folder ?? undefined),
    enabled: browsing,
    placeholderData: (prev) => prev,
  })
  const list = useQuery({
    queryKey: ['items', nav.listParams],
    queryFn: ({ signal }) => api.list({ ...nav.listParams, limit: LIMIT }, signal),
    enabled: !browsing,
    // Every search typed isn't worth keeping; lists are.
    gcTime: nav.q ? 5 * 60_000 : Infinity,
    // With no connection, what's on the device that fits. With one, that only fills the moment before a list
    // loads; a search waits on the last results instead, as the server finds more than its words.
    placeholderData: (prev) => {
      if (!waiting && nav.q) return prev
      const saved = savedRows(qc, nav.listParams)
      return waiting || saved.items.length ? saved : prev
    },
    // A search costs far more than a plain list, so it is rerun less often while something is processing.
    refetchInterval: (q) =>
      q.state.data?.meaning_pending ? 1000 : q.state.data?.items.some((i) => i.status === 'processing') ? (nav.q ? 10_000 : 2000) : false,
  })
  // A list that failed to load must not look like an empty library.
  const source = browsing ? folder : list
  const failed = source.isError && !source.data
  const topHit = nav.q && !list.isPlaceholderData ? list.data?.items[0]?.id : undefined
  useEffect(() => {
    if (topHit) prefetchItem(qc, topHit)
  }, [topHit, qc])

  // Older rows of a plain list, fetched a page at a time. Searches stop at their best LIMIT results.
  const [older, setOlder] = useState<{ key: string; items: ListItem[]; done: boolean; loading: boolean }>()
  const shown = older?.key === listKey ? older : undefined
  const firstPage = list.data?.items ?? []
  const pageIds = new Set(firstPage.map((i) => i.id))
  const items = (browsing ? folder.data?.items : [...firstPage, ...(shown?.items.filter((i) => !pageIds.has(i.id)) ?? [])]) ?? []
  const canShowMore = !browsing && !nav.q && firstPage.length >= LIMIT && !shown?.done
  const showMore = async () => {
    const key = listKey
    const have = shown?.items ?? []
    setOlder({ key, items: have, done: false, loading: true })
    try {
      const page = await api.list({ ...nav.listParams, limit: LIMIT, offset: LIMIT + have.length })
      setOlder((o) => (o?.key === key ? { key, items: [...have, ...page.items], done: page.items.length < LIMIT, loading: false } : o))
    } catch (e) {
      setOlder((o) => (o?.key === key ? { ...o, loading: false } : o))
      toast.error('Couldn’t load more', { description: (e as Error).message })
    }
  }
  const loading = browsing ? folder.isLoading : list.isLoading

  return {
    browsing,
    folder: browsing ? folder.data : undefined,
    list: list.data,
    /** Whether the rows are still the previous search's, shown until the new ones arrive. */
    stale: list.isPlaceholderData,
    items,
    /** With no connection, a list or search made from what's on the device, so it may be missing older items. */
    savedOnly: waiting && !browsing && list.isPlaceholderData,
    loading,
    error: failed ? (source.error as Error) : null,
    retry: source.refetch,
    canShowMore,
    showMore,
    loadingMore: !!shown?.loading,
  }
}
