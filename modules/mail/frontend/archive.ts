import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'
import { toast } from 'sonner'
import { api, type Inbox, type Thread } from './api'
import { persist } from './persist'
import { plural } from '@/lib/format'

export const KEY = ['mail']

/**
 * Conversations archived or unsubscribed from on this page, kept off it from the moment of the tap until the inbox
 * has been read again without them. The cached inbox itself is left alone, so taking one back out of this set
 * (when Gmail refused) shows it again straight away, wherever it was.
 */
const hidden = new Set<string>()
const listeners = new Set<() => void>()
/** A new function each time the set changes, so the query runs it again. */
const hiding =
  () =>
  (inbox: Inbox): Inbox =>
    hidden.size ? without(inbox, hidden) : inbox
let select = hiding()
const changed = () => {
  select = hiding()
  listeners.forEach((l) => l())
}
const hide = (ids: string[]) => (ids.forEach((id) => hidden.add(id)), changed())
const show = (ids: string[]) => (ids.forEach((id) => hidden.delete(id)), changed())

/** The inbox query's `select`: the inbox less anything being archived. Changes whenever that does. */
export function useHideArchiving() {
  return useSyncExternalStore(
    (l) => (listeners.add(l), () => listeners.delete(l)),
    () => select,
  )
}

export const without = (v: Inbox, ids: Set<string>): Inbox => {
  const keep = (list?: Thread[]) => list?.filter((t) => !ids.has(t.id))
  const summary = v.summary && { ...v.summary, points: v.summary.points.filter((p) => !ids.has(p.thread_id)) }
  return { ...v, summary, later: keep(v.later), away: keep(v.away), important: keep(v.important), new: keep(v.new), feed: keep(v.feed), promo: keep(v.promo), paper: keep(v.paper) }
}

/**
 * One notification for every archive and unsubscribe in a burst of taps: it says what is on its way and what is
 * done, and is updated as each tap and each answer comes in, instead of a stack of them.
 */
const TOAST = 'mail-actions'
type Tally = {
  batch: string
  /** Tapped while an earlier archive was on its way: they go together in the next one. */
  waiting: string[]
  archiving: number
  archived: number
  /** Conversations put back because they couldn't be archived, and the latest reason. */
  putBack: number
  why: string
  leaving: string[]
  left: string[]
  check: { sender: string; page: string | null }[]
  /** Senders whose lists couldn't be left. */
  stuck: { sender: string; why: string }[]
}
/** Names one notification's archives for the server. Not crypto.randomUUID, which plain http pages don't have. */
export const newBatch = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`
const fresh = (): Tally => ({
  batch: newBatch(),
  waiting: [],
  archiving: 0,
  archived: 0,
  putBack: 0,
  why: '',
  leaving: [],
  left: [],
  check: [],
  stuck: [],
})
let tally = fresh()

const senders = (names: string[]) => (names.length === 1 ? names[0] : plural(names.length, 'sender'))

/** What the notification says for a tally. Kept apart from sonner so it can be tested. What didn't work is said once,
 * when nothing is on its way any more, and first. */
export function describe(t: Omit<Tally, 'batch' | 'waiting'>) {
  const busy = t.archiving > 0 || t.leaving.length > 0
  const parts: string[] = []
  if (t.archived) parts.push(`Archived ${plural(t.archived, 'conversation')}`)
  if (t.archiving)
    parts.push(`${t.archived ? 'archiving' : 'Archiving'} ${t.archived ? t.archiving : plural(t.archiving, 'conversation')}…`)
  if (t.left.length) parts.push(`${parts.length ? 'unsubscribed' : 'Unsubscribed'} from ${senders(t.left)}`)
  if (t.leaving.length) parts.push(`${parts.length ? 'unsubscribing' : 'Unsubscribing'} from ${senders(t.leaving)}…`)
  if (t.check.length) parts.push(`${parts.length ? 'asked' : 'Asked'} ${senders(t.check.map((c) => c.sender))} to unsubscribe you`)
  const notes: string[] = []
  if (t.check.length)
    notes.push(`${t.check.length === 1 ? 'They' : 'Some'} didn’t confirm it. Harbour keeps their mail out of your inbox either way.`)
  const worked = parts.join(', ')
  const wrong: string[] = []
  if (t.putBack) wrong.push(`archive ${plural(t.putBack, 'conversation')}`)
  if (t.stuck.length) wrong.push(`unsubscribe from ${senders(t.stuck.map((s) => s.sender))}`)
  if (busy || !wrong.length) return { title: worked, description: notes.join(' ') || undefined, busy, failed: false }
  const back = t.putBack ? `${t.putBack === 1 ? 'It’s' : 'They’re'} back in your inbox.` : ''
  const why = sentence(t.why || t.stuck[t.stuck.length - 1].why)
  return {
    title: `Couldn’t ${wrong.join(' or ')}`,
    description: [why, back, worked && `${worked}.`, ...notes].filter(Boolean).join(' '),
    busy,
    failed: true,
  }
}

const sentence = (s: string) => (/[.!?…]$/.test(s) ? s : `${s}.`)

function render(qc: QueryClient) {
  const t = tally
  const { title, description, busy, failed } = describe(t)
  if (!title) return toast.dismiss(TOAST)
  const page = t.check.findLast((c) => c.page)?.page
  // Swiped away mid-way, it comes back with the answer; once everything has answered, the next tap starts afresh.
  const done = () => {
    if (tally === t && !describe(t).busy) tally = fresh()
  }
  const opts = {
    id: TOAST,
    description,
    // Stays up while anything is on its way, then long enough to read, and longer when there's something to do.
    duration: busy ? Infinity : t.check.length || failed ? 10_000 : 5000,
    onDismiss: done,
    onAutoClose: done,
    action:
      !busy && t.archived
        ? { label: 'Undo', onClick: () => undo(qc, t.batch, plural(t.archived, 'conversation')) }
        : page
          ? { label: 'Open page', onClick: () => window.open(page, '_blank', 'noopener') }
          : undefined,
    cancel: !busy && t.archived && page ? { label: 'Open page', onClick: () => window.open(page, '_blank', 'noopener') } : undefined,
  }
  if (failed) toast.error(title, opts)
  else toast(title, opts)
}

/** Puts one notification's archives back in the inbox. `what` is what that notification said it archived. */
export async function undo(qc: QueryClient, batch: string, what: string) {
  if (tally.batch === batch) tally = fresh()
  // Clears what the last notification under this id had: its button, its description and how long it stayed.
  const plain = { id: TOAST, description: undefined, action: undefined, cancel: undefined, onDismiss: undefined, onAutoClose: undefined }
  toast(`Putting ${what} back…`, { ...plain, duration: Infinity })
  try {
    const { restored } = await api.undo(batch)
    // Said once the mail is on the page again, not before.
    await qc.invalidateQueries({ queryKey: KEY })
    toast(restored ? `Put ${what} back in the inbox` : 'Nothing to put back', { ...plain, duration: 5000 })
  } catch (e) {
    toast.error((e as Error).message, { ...plain, duration: 10_000 })
    await qc.invalidateQueries({ queryKey: KEY })
  }
}

/** Sends a change to Gmail with the conversations off the page; puts them back if it fails. */
async function offPage<T>(qc: QueryClient, ids: () => string[], send: () => Promise<T>): Promise<T | Error> {
  hide(ids())
  // A reload already on its way would bring them back for a moment.
  qc.cancelQueries({ queryKey: KEY, exact: true })
  let out: T | Error
  try {
    out = await send()
  } catch (e) {
    out = e as Error
    show(ids())
  }
  if (!(out instanceof Error)) {
    // Read the inbox again before letting go of them, so they don't flash back in between.
    await qc.invalidateQueries({ queryKey: KEY, exact: true })
    show(ids())
  }
  return out
}

/** Archives conversations: off the page at once, all in one notification. */
export function useArchive() {
  const qc = useQueryClient()
  return async (threads: Thread[]) => {
    const ids = threads.map((t) => t.id).filter((id) => !hidden.has(id))
    if (!ids.length) return
    const t = tally
    // An error already shown is about earlier taps, and what it was about is back on the page.
    if (!describe(t).busy) Object.assign(t, { putBack: 0, why: '', stuck: [] })
    const sending = t.archiving > 0
    t.archiving += ids.length
    t.waiting.push(...ids)
    hide(ids)
    render(qc)
    if (!sending) await sendArchives(qc, t)
  }
}

/** Sends a notification's archives one request at a time, so a run of taps is a few requests rather than one each,
 * and a bad moment is one failure. Those that still fail after a while are put back on the page. */
async function sendArchives(qc: QueryClient, t: Tally) {
  while (t.waiting.length) {
    let ids: string[] = []
    const out = await offPage(
      qc,
      () => ids,
      () =>
        persist(() => {
          // What was tapped since the last try goes along.
          ids = [...ids, ...t.waiting.splice(0)]
          return api.archive(ids, t.batch)
        }),
    )
    t.archiving -= ids.length
    if (out instanceof Error) {
      t.putBack += ids.length
      t.why = out.message
      // Some may have been archived all the same, when only part of it failed.
      void qc.invalidateQueries({ queryKey: KEY, exact: true })
    } else t.archived += ids.length
    render(qc)
  }
}

/** Moves a conversation to the trash or spam: off the page at once, with Undo. */
export function useMove() {
  const qc = useQueryClient()
  return async (id: string, to: 'trash' | 'spam') => {
    if (hidden.has(id)) return
    const toastId = `mail-move-${id}`
    const batch = newBatch()
    const out = await offPage(
      qc,
      () => [id],
      () => api.move(id, to, batch),
    )
    qc.invalidateQueries({ queryKey: ['mail-find'] })
    if (out instanceof Error) return void toast.error('Couldn’t move it', { id: toastId, description: out.message })
    const back = async () => {
      try {
        await api.undo(batch)
        toast('Put back', { id: toastId, action: undefined, duration: 4000 })
      } catch (e) {
        toast.error('Couldn’t put it back', { id: toastId, description: (e as Error).message, action: undefined })
      }
      qc.invalidateQueries({ queryKey: KEY })
      qc.invalidateQueries({ queryKey: ['mail-find'] })
    }
    toast(to === 'trash' ? 'Moved to trash' : 'Reported as spam', {
      id: toastId,
      description: to === 'trash' ? 'It may be deleted for good after 30 days.' : undefined,
      action: { label: 'Undo', onClick: () => void back() },
    })
  }
}

/** Leaves a newsletter's mailing list in the background, with the sender's mail off the page from the tap. */
export function useUnsubscribe() {
  const qc = useQueryClient()
  return async (thread: Pick<Thread, 'id' | 'sender' | 'address' | 'list'>) => {
    if (hidden.has(thread.id)) return
    // Their other mail goes too, as the server archives everything from that list but what is starred or to reply to.
    const inbox = qc.getQueryData<Inbox>(KEY)
    const theirs = inbox
      ? [...(inbox.later ?? []), ...(inbox.important ?? []), ...(inbox.new ?? []), ...(inbox.feed ?? []), ...(inbox.promo ?? []), ...(inbox.paper ?? [])]
          .filter((t) => (t.list ?? t.address) === (thread.list ?? thread.address) && !t.later && !t.starred)
          .map((t) => t.id)
      : []
    const ids = [...new Set([thread.id, ...theirs])].filter((id) => !hidden.has(id))
    const t = tally
    t.leaving.push(thread.sender)
    render(qc)
    const out = await offPage(
      qc,
      () => ids,
      () => api.unsubscribe(thread.id),
    )
    // Opened again, the email says you've left.
    if (!(out instanceof Error)) void qc.invalidateQueries({ queryKey: ['mail', 'thread'] })
    if (tally !== t) return
    t.leaving.splice(t.leaving.indexOf(thread.sender), 1)
    if (out instanceof Error) t.stuck.push({ sender: thread.sender, why: out.message })
    else if (out.status === 'done') t.left.push(out.sender)
    else t.check.push({ sender: out.sender, page: out.page })
    render(qc)
  }
}
