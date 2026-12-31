import type { QueryClient } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'
import { toast } from 'sonner'
import { ApiError, form, json, keptAlive, requestNow, waitBeforeReading } from '../api/client'
import type { Item } from '../api/types'
import { sameHtml } from '../lib/drafts'
import { onReachChange, reach } from '../lib/reach'
import { readAll, savedFor, write } from './store'
import { copyText } from '../lib/copy'
import { newId } from '../lib/newId'

/**
 * Changes that couldn't reach the server, kept on the device and sent in the order they were made once it answers.
 * Each has a key the server remembers, so one sent twice (the answer to the first was lost) is only done once.
 */

export interface Change {
  key: string
  /** Its place in the order, and its key in the store. */
  at: string
  /** Whose library it is for. */
  owner: string
  method: 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  path: string
  body?: Record<string, unknown>
  /** Files to upload, sent with the body's fields as a form. */
  files?: { field: string; files: File[] }
  /** What it was, for saying it didn't work: "Add a task". */
  what: string
  /** Sent at least once, so the server may have it: from then on it stays as it is. */
  tried?: boolean
  /** Times the server failed on it. */
  failures?: number
}

export type NewChange = Pick<Change, 'method' | 'path' | 'body' | 'files' | 'what'>

/** Long enough for a slow connection, short enough not to leave someone waiting on a dead one. */
const ANSWER_MS = 12_000
const TRY_AGAIN_MS = 20_000
const MOST_FAILURES = 5
/** How long pages wait for changes to be sent before asking for their data. */
const READ_WAIT_MS = 8_000

let qc: QueryClient
let saveNow: () => Promise<void>
let waiting: Change[] = []
let sending: Promise<void> | null = null
/** Asked to send while already sending: something may have been added just as it finished. */
let again = false
/** After the server failed on a change, when to try it next. */
let notBefore = 0
const listeners = new Set<() => void>()
const savedListeners = new Set<(id: string, version: string) => void>()
const replacedListeners = new Set<(current: Item, copyId: string) => void>()

export const queryClient = () => qc

let made = 0
const place = () => `${String(Date.now()).padStart(15, '0')}-${String(made++).padStart(6, '0')}`

const noteId = (c: Change) => /^\/api\/items\/([0-9a-f]{32})$/.exec(c.path)?.[1]
/** The server has failed on it again and again. It's still kept and tried, but no longer holds up the others. */
const stuck = (c: Change) => (c.failures ?? 0) >= MOST_FAILURES
/** What a change is about: the ids in its address and its fields, such as the notebook a note goes in. */
const about = (c: Change) => {
  const { body_html: _, text: __, ...fields } = c.body ?? {}
  return `${c.path} ${JSON.stringify(fields)}`.match(/[0-9a-f]{32}/g) ?? [c.path]
}
const related = (a: Change, b: Change) => about(a).some((x) => about(b).includes(x))
const mine = (c: Change) => c.owner === (savedFor() ?? '')
/** Whether everything was sent, having tried for a few seconds. */
export async function allSent(): Promise<boolean> {
  notBefore = 0
  await Promise.race([sendWaiting(), new Promise<void>((r) => setTimeout(r, READ_WAIT_MS))])
  return !waiting.some(mine)
}

const tell = () => listeners.forEach((l) => l())

/** How many changes are still to be sent. */
export const useWaiting = (): number =>
  useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => void listeners.delete(l)
    },
    () => waiting.filter(mine).length,
  )

/** Called with a note's new version when a change to its text is sent later, so an open editor builds on that. */
export const onNoteSaved = (l: (id: string, version: string) => void) => void savedListeners.add(l)

/** Called when a note's own text was put in a copy, because the note had changed elsewhere to `current`. */
export function onNoteReplaced(l: (current: Item, copyId: string) => void): () => void {
  replacedListeners.add(l)
  return () => void replacedListeners.delete(l)
}

const post = <T>(c: Change): Promise<T> => {
  const init = c.files
    ? { ...form({ ...(c.body as Record<string, string>), [c.files.field]: c.files.files }), method: c.method }
    : keptAlive(json(c.method, c.body))
  return requestNow<T>(
    c.path,
    { ...init, headers: { ...init.headers, 'Idempotency-Key': c.key } },
    // An upload takes as long as it takes.
    c.files ? undefined : ANSWER_MS,
  )
}

/**
 * Sends a change, or keeps it to send later when the server can't be reached. `guess` shows it on the pages meanwhile
 * and returns what the server would have answered.
 */
export async function sendOrKeep<T>(change: NewChange, guess: () => T): Promise<T> {
  const c: Change = { ...change, key: newId(), at: place(), owner: savedFor() ?? '' }
  // Behind changes still waiting, or it could overtake one it builds on.
  if (!waiting.some((w) => mine(w) && (!stuck(w) || related(w, c))) && reach() === 'ok') {
    try {
      return await post<T>(c)
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 0)) throw e
      c.tried = true
    }
  }
  if (!(await keep(c))) throw new ApiError(0, 'Couldn’t reach Harbour, and there’s no room to keep this on the device.')
  const answer = guess()
  void saveNow()
  void sendWaiting()
  return answer
}

async function keep(c: Change): Promise<boolean> {
  // Typing in a note saves every pause: one change holds the latest of each field rather than each step on the way.
  const last = waiting.findLast((w) => w.path === c.path || w.path.startsWith(`${c.path}/`))
  if (last && !last.tried && last.path === c.path && c.method === 'PATCH' && last.method === 'PATCH' && c.path.startsWith('/api/items/')) {
    last.body = { ...c.body, ...last.body, ...c.body, ...(last.body?.base_version ? { base_version: last.body.base_version } : {}) }
    return write('changes', [[last.at, last]])
  }
  // A note still to be created takes them in too, so it arrives whole.
  const made = c.method === 'PATCH' && !last && waiting.find((w) => w.path === '/api/items' && !w.tried && w.body?.id === noteId(c))
  if (made && Object.keys(c.body!).every((k) => ['title', 'body_html', 'notebook_id', 'tags', 'base_version'].includes(k))) {
    const { base_version: _, ...rest } = c.body!
    made.body = { ...made.body, ...rest }
    return write('changes', [[made.at, made]])
  }
  waiting.push(c)
  tell()
  const kept = await write('changes', [[c.at, c]])
  if (!kept) drop(c)
  return kept
}

function drop(c: Change) {
  waiting = waiting.filter((w) => w !== c)
  tell()
  return write('changes', [], [c.at])
}

/** Sends what is waiting, oldest first, until it's all gone or the server stops answering. */
export function sendWaiting(): Promise<void> {
  if (sending) {
    again = true
    return sending
  }
  if (!waiting.some(mine) || reach() !== 'ok' || Date.now() < notBefore) return Promise.resolve()
  // One window at a time.
  const run = () => sendAll().catch((e) => console.error(e))
  sending = Promise.resolve(navigator.locks ? navigator.locks.request('harbour-changes', run) : run()).then(() => {
    sending = null
    if (again) {
      again = false
      void sendWaiting()
    }
  })
  return sending
}

async function sendAll() {
  notBefore = Date.now() + TRY_AGAIN_MS
  await catchUp()
  let sent = 0
  // Those that failed this time round, and what builds on them, wait for the next.
  const held: Change[] = []
  const next = () => waiting.find((w) => mine(w) && !held.includes(w) && !held.some((h) => related(h, w)))
  for (let c = next(); c; c = next()) {
    if (!c.tried) {
      c.tried = true
      await write('changes', [[c.at, c]])
    }
    try {
      const answer = await post<unknown>(c)
      adopt(c, answer)
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0
      if (status === 0 || status === 401 || status === 429 || status === 503) break
      if (status >= 500) {
        c.failures = (c.failures ?? 0) + 1
        await write('changes', [[c.at, c]])
        if (!stuck(c)) break
        if (c.failures === MOST_FAILURES)
          toast.error('A change couldn’t be saved yet', {
            description: `${c.what}. It’s kept on this device, and Harbour keeps trying.`,
            duration: 20_000,
          })
        held.push(c)
        continue
      }
      if (!(await refused(c, e as ApiError))) break
    }
    await drop(c)
    sent++
  }
  if (!waiting.some(mine)) notBefore = 0
  // The server's own answers now replace the guesses.
  if (sent) void qc.invalidateQueries()
}

/** What other windows added, and without what they have sent. */
async function catchUp() {
  const kept = await readAll<Change>('changes')
  const here = new Map(waiting.map((c) => [c.at, c]))
  const there = new Set(kept.map((c) => c.at))
  const next = kept.map((c) => here.get(c.at) ?? c)
  // One added in this moment may not be written yet.
  next.push(...waiting.filter((c) => !there.has(c.at) && Number(c.at.slice(0, 15)) > Date.now() - 1000))
  waiting = next.sort((a, b) => a.at.localeCompare(b.at))
  tell()
}

const changesText = (c: Change) => c.method === 'PATCH' && !!noteId(c) && c.body?.body_html !== undefined

/** Takes in the server's answer to a change to a note: the version later changes build on, and what it now holds. */
function adopt(c: Change, answer: unknown) {
  const created = c.method === 'POST' && c.path === '/api/items'
  const id = created ? (c.body?.id as string) : noteId(c)
  if (!id || !(created || c.method === 'PATCH')) return
  const item = answer as Item
  const later = waiting.filter((w) => w !== c && noteId(w) === id)
  for (const w of later) {
    if (w.body?.body_html === undefined || !(created || changesText(c))) continue
    w.body.base_version = item.body_version
    void write('changes', [[w.at, w]])
  }
  if (created || changesText(c)) savedListeners.forEach((l) => l(id, item.body_version))
  if (!later.length && !qc.isMutating({ mutationKey: ['save', id] })) qc.setQueryData(['item', id], item)
  else qc.setQueryData<Item>(['item', id], (old) => old && { ...old, body_version: item.body_version })
}

const openNote = (id: string) => ({ label: 'Open', onClick: () => window.location.assign(`/?item=${id}`) })

/** The server won't take a change. Typed text is never lost to that: it becomes a note of its own. Returns whether
 * the change is dealt with. */
async function refused(c: Change, e: ApiError): Promise<boolean> {
  // Already gone, which is what was wanted.
  if (e.status === 404 && c.method === 'DELETE') return true
  if (changesText(c) && (e.status === 409 || e.status === 404)) {
    const id = noteId(c)!
    const { body_html, base_version: _, ...rest } = c.body as { body_html: string; base_version?: string; title?: string }
    try {
      const current = e.status === 409 ? await requestNow<Item>(`/api/items/${id}`) : null
      if (current && sameHtml(current.body_html, body_html)) {
        adopt(c, current)
        return true
      }
      const old = qc.getQueryData<Item>(['item', id])
      const name = rest.title ?? current?.title ?? old?.title ?? ''
      const copy = await requestNow<Item>('/api/items', {
        ...json('POST', {
          id: c.key,
          title: current ? `${name || 'Untitled'} (conflict copy)` : name,
          body_html,
          notebook_id: (current ?? old)?.notebook_id ?? null,
        }),
        headers: { 'Content-Type': 'application/json', 'Idempotency-Key': `${c.key}-copy` },
      })
      // Edits after this one were made to this version of the text, so they follow it.
      for (const w of waiting) {
        if (w === c || noteId(w) !== id || !changesText(w)) continue
        w.path = `/api/items/${copy.id}`
        w.body!.base_version = copy.body_version
        await write('changes', [[w.at, w]])
      }
      if (current) {
        // What else changed with the text, such as its tags, still applies to the note itself.
        const item = Object.keys(rest).length ? await requestNow<Item>(`/api/items/${id}`, json('PATCH', rest)) : current
        adopt(c, item)
        replacedListeners.forEach((l) => l(item, copy.id))
        toast.warning('A note you edited offline was also changed elsewhere', {
          description: 'It shows the version from elsewhere. Your edits were saved as a separate note.',
          action: openNote(copy.id),
          duration: 20_000,
        })
      } else {
        toast.warning('A note you edited offline had been deleted elsewhere', {
          description: 'Your version was saved as a new note.',
          action: openNote(copy.id),
          duration: 20_000,
        })
      }
      return true
    } catch (failed) {
      // Without an answer it's tried again; a second refusal would only repeat for ever.
      if (failed instanceof ApiError && failed.status >= 400 && failed.status < 500) return giveUp(c, failed)
      return false
    }
  }
  return giveUp(c, e)
}

/** The words in a change, as plain text. */
function words(c: Change): string {
  const { text, body_html } = c.body ?? {}
  if (typeof text === 'string') return text.trim()
  if (typeof body_html !== 'string') return ''
  const lines = body_html.replace(/<br\s*\/?>|<\/(p|li|h\d|div|tr|pre|blockquote)>/g, '$&\n')
  return (new DOMParser().parseFromString(lines, 'text/html').body.textContent ?? '').trim()
}

function giveUp(c: Change, e: Error): true {
  const typed = words(c)
  const said = toast.error('A change you made offline wasn’t saved', {
    description: `${c.what}: ${e.message}`,
    // This is the last of what was typed, so it stays until it's been seen.
    ...(typed
      ? {
          duration: Infinity,
          action: {
            label: 'Copy the text',
            onClick: (e) => {
              // Pressing it closes the message, which has to stay when the text couldn't be copied.
              e.preventDefault()
              void copyText(typed).then((copied) => copied && toast.dismiss(said))
            },
          },
        }
      : { duration: 20_000 }),
  })
  return true
}

/** Starts sending: now, when the connection returns, when the app is opened again, and every so often in between. */
export async function startSending(client: QueryClient, savePages: () => Promise<void>) {
  qc = client
  saveNow = savePages
  // Pages ask for their data after waiting changes are sent, or they would show what was there before them.
  waitBeforeReading(() =>
    waiting.some(mine) && reach() === 'ok' && (sending || Date.now() >= notBefore)
      ? Promise.race([sendWaiting(), new Promise<void>((r) => setTimeout(r, READ_WAIT_MS))])
      : undefined,
  )
  await catchUp()
  const send = () => void sendWaiting()
  onReachChange(() => {
    notBefore = 0
    send()
  })
  document.addEventListener('visibilitychange', () => document.visibilityState === 'visible' && send())
  setInterval(send, TRY_AGAIN_MS)
  send()
}
