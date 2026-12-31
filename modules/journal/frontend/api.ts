import type { QueryClient } from '@tanstack/react-query'
import { query, request, serverUrl } from '@/api'
import { newId } from '@/lib/newId'
import { sendOrKeep } from '@/offline/outbox'

export interface Entry {
  id: string
  /** The day it's about, yyyy-MM-dd. */
  day: string
  text: string
  /** When it was written, which may be on a later day. */
  written_at: string
  /** Pictures and documents that came with an older note. */
  files?: EntryFile[]
}

export interface EntryFile {
  id: string
  filename: string
  mime: string
}

export interface Entries {
  entries: Entry[]
  /** There are older ones than these. */
  more: boolean
}

export interface Pattern {
  title: string
  detail: string
  /** The entries that show it, newest first. */
  entries: Entry[]
}

export interface Patterns {
  patterns: Pattern[]
  /** Recent entries speak of being in danger or despair. */
  hard: boolean
  looked_at: string | null
  /** The first day read. */
  since: string | null
  /** How many entries were read. */
  read: number
  /** Entries written since. */
  new: number
  total: number
  /** The fewest entries patterns can be looked for in. */
  fewest: number
  looking: boolean
  /** The AI that reads the entries, or null when none is set up. */
  reader: string | null
  /** The AI runs on the same computer as Harbour. */
  stays_here: boolean
}

export const ENTRIES = ['journal', 'entries']
export const PATTERNS = ['journal', 'patterns']

export const api = {
  /** The latest entries, or the latest that say `q`. */
  entries: (limit: number, q?: string) => request<Entries>(`/api/journal${query({ limit, q })}`),
  patterns: () => request<Patterns>('/api/journal/patterns'),
  look: () => request<Patterns>('/api/journal/patterns', { method: 'POST' }),
}

export const fileUrl = (f: EntryFile) => serverUrl(`/api/journal/files/${f.id}`)

const newestFirst = (a: Entry, b: Entry) => b.day.localeCompare(a.day) || b.written_at.localeCompare(a.written_at)

/** Shows a change at once and sends it, or keeps it to send when there is a connection. */
async function change(qc: QueryClient, show: (entries: Entry[]) => Entry[], send: () => Promise<void>) {
  await qc.cancelQueries({ queryKey: ENTRIES })
  qc.setQueriesData<Entries>({ queryKey: ENTRIES }, (old) => old && { ...old, entries: show(old.entries).sort(newestFirst) })
  try {
    await send()
  } finally {
    // Also after a failure, which puts back what is really there.
    void qc.invalidateQueries({ queryKey: ['journal'] })
  }
}

export const newEntry = (day: string, text: string): Entry => ({ id: newId(), day, text, written_at: new Date().toISOString() })

/** Adds an entry, or puts back one just deleted. */
export const addEntry = (qc: QueryClient, e: Entry) =>
  change(
    qc,
    (list) => [e, ...list.filter((x) => x.id !== e.id)],
    () => sendOrKeep<void>({ method: 'POST', path: '/api/journal', body: { ...e }, what: 'Add to your journal' }, () => {}),
  )

/** `was` is the text the edit began from: if the entry was changed elsewhere since, both are kept. */
export const changeEntry = (qc: QueryClient, id: string, changes: Pick<Entry, 'day' | 'text'>, was: string) =>
  change(
    qc,
    (list) => list.map((x) => (x.id === id ? { ...x, ...changes } : x)),
    () =>
      sendOrKeep<void>(
        { method: 'PATCH', path: `/api/journal/${id}`, body: { ...changes, was }, what: 'Change a journal entry' },
        () => {},
      ),
  )

export const deleteEntry = (qc: QueryClient, id: string) =>
  change(
    qc,
    (list) => list.filter((x) => x.id !== id),
    () => sendOrKeep<void>({ method: 'DELETE', path: `/api/journal/${id}`, what: 'Delete a journal entry' }, () => {}),
  )
