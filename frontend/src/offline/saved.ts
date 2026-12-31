import type { Query, QueryClient, QueryKey } from '@tanstack/react-query'
import type { Brief, Capabilities, ListParams, Task } from '../api'
import { BIRTHDAYS, EVERYONE } from '../lib/people'
import { modules } from '../modules'
import { readAll, savedFor, saveFor, wipe, write } from './store'

/**
 * The last data each page showed, kept on the device. The app opens with it at once, then asks the server for
 * anything newer, so a slow connection only delays what has changed and no connection still leaves something to read.
 */

interface Saved {
  key: QueryKey
  data: unknown
  /** When the server sent it, or 0 for something known to have changed since. */
  at: number
}

/** Pages kept, by how their query key begins. Modules add theirs with `offline.keep`. */
const kept = (): QueryKey[] =>
  (keys ??= [
    ...['capabilities', 'brief', 'tasks', 'reminders', 'notebooks', 'tags', 'stats', 'searches', 'today-order', 'items', 'drive-name'].map(
      (k) => [k],
    ),
    ['calendar'],
    // Everyone, but not who each search found.
    [...EVERYONE, ''],
    BIRTHDAYS,
    ['meetings', 'today'],
    ['item'],
    ...modules.flatMap((m) => m.offline?.keep ?? []),
  ])
let keys: QueryKey[] | undefined
const MONTH = 30 * 24 * 3600_000
const SAVE_EVERY_MS = 1000

const startsWith = (key: QueryKey, prefix: QueryKey) => prefix.every((p, i) => key[i] === p)

export function keeps(key: QueryKey): boolean {
  if (!kept().some((p) => startsWith(key, p))) return false
  // A note and what it's connected to, but not its history or suggestions.
  if (key[0] === 'item') return key.length === 2 || (key.length === 3 && key[2] === 'connections')
  // Lists, but not every search ever typed, nor the trash.
  const params = key[0] === 'items' && typeof key[1] === 'object' ? (key[1] as ListParams | null) : null
  return !params?.q && !params?.trashed
}

/** What the app waits for as it opens is in 'pages'; the rest is in 'notes' and follows. */
const storeFor = (key: QueryKey) =>
  key[0] === 'item' || modules.some((m) => m.offline?.keepLater?.some((p) => startsWith(key, p))) ? 'notes' : 'pages'

/** A page saved on an earlier day, brought to today: what was due by then plus what is due now. */
function bringToToday(qc: QueryClient, saved: Map<string, Saved>, today: string) {
  const brief = qc.getQueryData<Brief>(['brief'])
  const open = qc.getQueryData<Task[]>(['tasks', 'open', null])
  if (brief && open && brief.date !== today) {
    qc.setQueryData<Brief>(['brief'], { ...brief, date: today, tasks: open.filter((t) => t.due && t.due <= today) }, { updatedAt: 0 })
  }
  const events = saved.get(JSON.stringify(['calendar', 'today']))
  // Yesterday's events mustn't be shown as today's. A module that knows today's puts them back.
  if (events && localDay(new Date(events.at)) !== today) qc.removeQueries({ queryKey: ['calendar', 'today'], exact: true })
  for (const m of modules) m.offline?.restored?.(qc, today)
}

export const localDay = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

async function putBack(qc: QueryClient, store: 'pages' | 'notes') {
  const all = await readAll<Saved>(store)
  const old: string[] = []
  const back = new Map<string, Saved>()
  for (const s of all) {
    const id = JSON.stringify(s.key)
    if (!keeps(s.key) || storeFor(s.key) !== store || (s.key[0] !== 'item' && s.at && s.at < Date.now() - MONTH)) old.push(id)
    // Anything already loaded is newer.
    else if (qc.getQueryData(s.key) === undefined) {
      // However new, it's asked for again: a change made as the app closed may not have been saved here.
      qc.setQueryData(s.key, s.data, { updatedAt: Math.min(s.at, Date.now() - 5_000) })
      back.set(id, s)
    }
  }
  if (old.length) void write(store, [], old)
  return back
}

/** Fills the pages from the device. Resolves once they can be shown; notes and the like follow, as there are more of them. */
export async function restore(qc: QueryClient): Promise<void> {
  for (const key of kept()) qc.setQueryDefaults(key, { gcTime: Infinity })
  const pages = await putBack(qc, 'pages')
  bringToToday(qc, pages, localDay(new Date()))
  notesBack = putBack(qc, 'notes')
}

/** Resolves once the saved notes are back too. */
let notesBack: Promise<unknown> = Promise.resolve()
export const notesRestored = () => notesBack

const dirty = new Map<string, Query | null>()
let timer: ReturnType<typeof setTimeout> | undefined

async function save() {
  clearTimeout(timer)
  timer = undefined
  if (!dirty.size) return
  const batch = [...dirty]
  dirty.clear()
  for (const store of ['pages', 'notes'] as const) {
    const mine = batch.filter(([id]) => storeFor(JSON.parse(id)) === store)
    const put = mine.flatMap(([id, q]): [string, Saved][] =>
      q?.state.data === undefined
        ? []
        : [[id, { key: q.queryKey, data: q.state.data, at: q.state.isInvalidated ? 0 : q.state.dataUpdatedAt }]],
    )
    const remove = mine.filter(([, q]) => q?.state.data === undefined).map(([id]) => id)
    if (put.length || remove.length) await write(store, put, remove)
  }
}

/** Saves now rather than in a moment: the app may be about to close. */
export const saveNow = () => save()

/** Keeps the device's copy in step with what the pages show. */
export function keepSaved(qc: QueryClient) {
  const mark = (q: Query, gone = false) => {
    if (!keeps(q.queryKey)) return
    // The key as saved: without its undefined parts, so it reads back the same.
    dirty.set(JSON.stringify(q.queryKey), gone ? null : q)
    timer ??= setTimeout(() => void save(), SAVE_EVERY_MS)
  }
  qc.getQueryCache().subscribe((e) => {
    if (e.type === 'removed') return mark(e.query, true)
    if (e.type !== 'updated') return
    if (e.action.type === 'success' || e.action.type === 'invalidate') mark(e.query)
    if (e.action.type === 'success' && e.query.queryKey[0] === 'capabilities') noteOwner(qc, e.query.state.data as Capabilities)
  })
  document.addEventListener('visibilitychange', () => document.visibilityState === 'hidden' && void save())
  window.addEventListener('pagehide', () => void save())
}

/** Someone else signing in on this device must not be shown the last person's notes. */
function noteOwner(qc: QueryClient, caps: Capabilities) {
  const owner = caps.account?.id ?? ''
  const before = savedFor()
  saveFor(owner)
  if (before !== null && before !== owner) void forgetSaved(qc)
}

/** Takes the pages and notes off the device. Changes still to be sent stay, unless `changesToo`. */
export async function forgetSaved(qc?: QueryClient, changesToo = false) {
  qc?.removeQueries({ predicate: (q) => q.queryKey[0] !== 'capabilities' && !q.isActive() })
  if (qc) void qc.resetQueries({ predicate: (q) => q.queryKey[0] !== 'capabilities' && q.isActive() })
  clearTimeout(timer)
  timer = undefined
  dirty.clear()
  await Promise.all([
    wipe('pages'),
    wipe('notes'),
    wipe('meta'),
    ...(changesToo ? [wipe('changes')] : []),
    'caches' in window ? caches.delete('pictures').catch(() => {}) : undefined,
  ])
}
