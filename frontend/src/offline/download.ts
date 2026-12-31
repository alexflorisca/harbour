import type { QueryClient } from '@tanstack/react-query'
import { api, type Item, type OfflineNotes } from '../api'
import { getDraft } from '../lib/drafts'
import { EVERYONE } from '../lib/people'
import { onReachChange, reach } from '../lib/reach'
import { modules } from '../modules'
import { keeps, notesRestored } from './saved'
import { read, write } from './store'

/**
 * Fetches what may be wanted with no connection, before it's asked for: recent and pinned notes, tasks, reminders,
 * lists, contacts, and what each module adds. It waits until the page in view has loaded.
 */

const EVERY_MS = 10 * 60_000
const AFTER_START_MS = 4_000
/** A note opened long ago and no longer among the recent ones is let go after this long. */
const KEEP_OPENED_MS = 60 * 24 * 3600_000
const FRESH = 5 * 60_000
const HAVE = 'note-versions'

let last = 0
let running = false

async function download(qc: QueryClient) {
  if (running || Date.now() - last < EVERY_MS || reach() !== 'ok' || document.visibilityState !== 'visible') return
  if (!qc.getQueryData(['capabilities'])) return
  running = true
  try {
    const off = qc.getQueryData<{ modules_off?: string[] }>(['capabilities'])?.modules_off ?? []
    const page = (queryKey: unknown[], queryFn: () => Promise<unknown>) => qc.prefetchQuery({ queryKey, queryFn, staleTime: FRESH })
    // One after another, so they don't hold up anything the person opens meanwhile.
    await page(['tasks', 'open', null], () => api.tasks(false))
    await page(['tasks', 'lists'], api.taskLists)
    await page(['reminders', false], () => api.reminders(false))
    await page(['notebooks'], api.notebooks)
    await page(['tags'], api.tags)
    await page([...EVERYONE, ''], () => api.contacts())
    await page(['items', {}], () => api.list({ limit: 200 }))
    for (const m of modules) if (!m.optional || !off.includes(m.name)) await m.offline?.download?.(qc)
    await notes(qc)
    last = Date.now()
  } catch {
    /* the connection went: next time */
  } finally {
    running = false
  }
}

async function notes(qc: QueryClient) {
  await notesRestored()
  const have = (await read<Record<string, string>>('meta', HAVE)) ?? {}
  for (const id of Object.keys(have)) if (!qc.getQueryData(['item', id])) delete have[id]
  for (let more = true; more;) {
    const got: OfflineNotes = await api.offlineNotes(have)
    for (const { item, version } of got.notes) {
      have[item.id] = version
      if (!inUse(qc, item.id)) qc.setQueryData<Item>(['item', item.id], item)
    }
    const wanted = new Set(got.ids)
    for (const id of Object.keys(have)) if (!wanted.has(id)) delete have[id]
    await write('meta', [[HAVE, have]])
    more = got.more && got.notes.length > 0
    if (!more) letGo(qc, wanted)
  }
}

/** Whether a note is open or has changes on their way, so a downloaded copy mustn't replace it. */
const inUse = (qc: QueryClient, id: string) =>
  !!qc
    .getQueryCache()
    .find({ queryKey: ['item', id], exact: true })
    ?.getObserversCount() ||
  qc.isMutating({ mutationKey: ['save', id] }) > 0 ||
  !!getDraft(id)

function letGo(qc: QueryClient, wanted: Set<string>) {
  const since = Date.now() - KEEP_OPENED_MS
  qc.removeQueries({
    queryKey: ['item'],
    type: 'inactive',
    predicate: (q) => keeps(q.queryKey) && !wanted.has(q.queryKey[1] as string) && q.state.dataUpdatedAt < since,
  })
}

/** Downloads soon after the app opens, then every so often while it is in use. */
export function downloadNowAndThen(qc: QueryClient) {
  const soon = () => setTimeout(() => void download(qc), AFTER_START_MS)
  soon()
  onReachChange(() => reach() === 'ok' && soon())
  document.addEventListener('visibilitychange', () => document.visibilityState === 'visible' && soon())
  setInterval(() => void download(qc), EVERY_MS)
}
