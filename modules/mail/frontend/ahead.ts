import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { reach } from '@/lib/reach'
import { api, type Conversation, type Inbox, type Thread } from './api'
import { KEY } from './archive'

/** Emails read before they're opened. Each comes from Gmail, which takes a moment, so those in the inbox are fetched in the
 * background and kept on the device. Opened, one shows at once and is then checked with Gmail. Pictures aren't fetched until
 * then, as asking for them would tell the sender it had been read. */

export const THREADS = ['mail', 'thread']
export const threadKey = (id: string) => [...THREADS, id]

/** What someone could get through before the next look, without spending long on Gmail's allowance. */
const MOST = 40
/** One that has left the inbox stays a while, for looking at again. */
const KEEP_MS = 7 * 24 * 3600_000

/** The inbox's conversations, those most likely to be opened first. */
export const likely = (v: Inbox): Thread[] =>
  [
    ...(v.later ?? []),
    ...[...(v.important ?? []), ...(v.new ?? [])].sort((a, b) => b.at.localeCompare(a.at)),
    ...(v.feed ?? []),
    ...(v.promo ?? []),
    ...(v.paper ?? []),
    ...(v.away ?? []),
  ].slice(0, MOST)

/** Whether the copy kept has everything written so far. How it's marked is put right when it's opened. */
const has = (qc: QueryClient, t: Thread) => {
  const newest = qc.getQueryData<Conversation>(threadKey(t.id))?.messages.at(-1)
  return !!newest && newest.at >= t.at
}

let reading = false
/** The one being fetched now, by its id. */
let fetching: string | null = null

/** Opens a conversation that is being read ahead at that moment by asking again, as something someone is waiting for.
 * Reading ahead gives way to everything else, so its answer can be many seconds off. */
export function useOpened(id: string) {
  const qc = useQueryClient()
  useEffect(() => {
    if (fetching !== id || qc.getQueryData(threadKey(id))) return
    void qc.cancelQueries({ queryKey: threadKey(id) }).then(() => qc.refetchQueries({ queryKey: threadKey(id) }))
  }, [qc, id])
}

/** Fetches the inbox's conversations that aren't kept yet, or that someone has written in since. One at a time: opening
 * one meanwhile comes first. */
export async function readAhead(qc: QueryClient) {
  if (reading) return
  reading = true
  // Asked for once each: one that can't be read isn't asked for again until the next look.
  const tried = new Set<string>()
  try {
    // The inbox may change while they're being fetched.
    for (;;) {
      const inbox = qc.getQueryData<Inbox>(KEY)
      if (!inbox?.granted || reach() !== 'ok' || document.visibilityState !== 'visible') return
      const next = likely(inbox).find((t) => !tried.has(t.id) && !has(qc, t))
      if (!next) return letGo(qc, inbox)
      tried.add(next.id)
      fetching = next.id
      await qc.prefetchQuery({ queryKey: threadKey(next.id), queryFn: () => api.threadAhead(next.id), staleTime: 0, retry: false })
    }
  } finally {
    reading = false
    fetching = null
  }
}

function letGo(qc: QueryClient, inbox: Inbox) {
  const here = new Set(likely(inbox).map((t) => t.id))
  qc.removeQueries({
    queryKey: THREADS,
    type: 'inactive',
    predicate: (q) => !here.has(q.queryKey[2] as string) && q.state.dataUpdatedAt < Date.now() - KEEP_MS,
  })
}

export async function download(qc: QueryClient) {
  await qc.prefetchQuery({ queryKey: KEY, queryFn: api.inbox, staleTime: 5 * 60_000 })
  // Not waited for: a first read of the whole inbox would hold up the notes that are fetched after this.
  void readAhead(qc)
}

/** Reads ahead whenever the inbox on show has something new. */
export function useReadAhead(inbox: Inbox | undefined) {
  const qc = useQueryClient()
  const newest = inbox && likely(inbox).map((t) => t.id + t.at).join()
  useEffect(() => {
    if (newest) void readAhead(qc)
  }, [qc, newest])
}
