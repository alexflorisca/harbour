/** Asking the server, with the address and key from the extension's preferences. */
import { getPreferenceValues, open, openExtensionPreferences, showToast, Toast } from '@raycast/api'
import { randomUUID } from 'node:crypto'
import type {
  About,
  Action,
  AskEvent,
  CalendarDays,
  Contact,
  Found,
  FoundRecord,
  Habit,
  Inbox,
  Item,
  Notebook,
  PersonRelated,
  Plan,
  Saved,
  Task,
  TaskList,
  TaskNeeds,
  Today,
} from './types'
import { cleanAddress, readEvents } from './words'

const prefs = () => getPreferenceValues<Preferences>()

/** Something to tell the person. `setup` is when the address or the key is what needs looking at. */
export class Problem extends Error {
  constructor(
    message: string,
    public setup = false,
  ) {
    super(message)
  }
}

export function address(): string {
  try {
    return cleanAddress(prefs().address)
  } catch {
    throw new Problem('The address in the extension’s settings isn’t a web address.', true)
  }
}

/** A page of Harbour's, from its path, or an address elsewhere as it is. */
export const pageUrl = (to: string) => (/^[a-z][a-z\d+.-]*:/i.test(to) ? to : address() + (to.startsWith('/') ? to : `/${to}`))
export const openPage = (to: string) => open(pageUrl(to), prefs().openIn)

export const itemPage = (id: string) => `/?item=${encodeURIComponent(id)}`
export const taskPage = (id: string) => `/tasks?task=${encodeURIComponent(id)}`
export const contactPage = (id: string) => `/contacts?${new URLSearchParams({ contact: id })}`
export const emailPage = (id: string) => `/email?${new URLSearchParams({ mail: id })}`
export const writePage = (to: string) => `/email?${new URLSearchParams({ letter: `mailto:${to}` })}`
export const eventPage = (e: { id: string; account_id?: string }) =>
  `/calendar?${new URLSearchParams({ event: e.id, ...(e.account_id ? { account: e.account_id } : {}) })}`

/** An id made here, so that a request sent twice adds one thing. */
export const newId = () => randomUUID().replaceAll('-', '')

type Query = Record<string, string | number | boolean | undefined>

async function send(method: string, path: string, { query, body, signal }: { query?: Query; body?: unknown; signal?: AbortSignal } = {}) {
  const url = new URL(address() + path)
  for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined) url.searchParams.set(k, String(v))
  const headers: Record<string, string> = {}
  const key = prefs().key?.trim()
  if (key) headers.Authorization = `Bearer ${key}`
  if (body !== undefined && !(body instanceof FormData)) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch(url, {
      method,
      headers,
      signal,
      body: body instanceof FormData ? body : body === undefined ? undefined : JSON.stringify(body),
    })
  } catch (e) {
    if (signal?.aborted) throw e
    throw new Problem(`Can’t reach Harbour at ${url.host}. Is it running, and are you on its network?`, true)
  }
  if (res.ok) return res
  if (res.status === 401) throw new Problem('Harbour didn’t take the key. Make one in its Settings → Connections → Raycast.', true)
  const said = ((await res.json().catch(() => null)) as { detail?: unknown } | null)?.detail
  throw new Problem(typeof said === 'string' ? said : `Harbour answered with an error (${res.status}).`)
}

async function ask<T>(method: string, path: string, options?: Parameters<typeof send>[2]): Promise<T> {
  const res = await send(method, path, options)
  if (res.status === 204) return undefined as T
  // Harbour answers with JSON; a page here is some other site's, or its sign-in.
  if (!res.headers.get('content-type')?.includes('json')) throw new Problem('There’s no Harbour at that address.', true)
  return (await res.json()) as T
}

const get = <T>(path: string, query?: Query, signal?: AbortSignal) => ask<T>('GET', path, { query, signal })
const post = <T>(path: string, body?: unknown) => ask<T>('POST', path, { body })
const id = encodeURIComponent

export const api = {
  about: () => get<About>('/api/keys/about'),

  find: (q: string, source: string | undefined, signal?: AbortSignal) =>
    get<Found>('/api/items', { q: q || undefined, source, limit: 30, sort: q ? undefined : 'updated' }, signal),
  records: (q: string, signal?: AbortSignal) => get<FoundRecord[]>('/api/search/records', { q }, signal),
  /** Ranks it higher the next time. */
  opened: (q: string, item_id: string) => post<void>('/api/search/opened', { q, item_id }),
  related: (item: string) => get<Item[]>(`/api/items/${id(item)}/related`, { limit: 10 }),
  read: (item: string) => get<{ title: string; markdown: string }>(`/api/items/${id(item)}/markdown`),

  addNote: (note: { title?: string; markdown: string; answer?: boolean; notebook_id?: string; tags?: string[] }) =>
    post<Item>('/api/items', { id: newId(), ...note }),
  notebooks: () => get<Notebook[]>('/api/notebooks'),
  tags: () => get<{ id: string; name: string }[]>('/api/tags'),
  clip: (page: { url: string; html?: string; title?: string }) => post<Item & { existing: boolean }>('/api/clip', page),
  upload: (files: FormData) => post<{ ids: string[] }>('/api/upload', files),
  addEntry: (day: string, text: string) =>
    post<void>('/api/journal', {
      id: newId(),
      day,
      text,
      written_at: new Date().toISOString(),
    }),

  tasks: () => get<Task[]>('/api/tasks'),
  lists: () => get<TaskList[]>('/api/tasks/lists'),
  needs: (task: string) => get<TaskNeeds>(`/api/tasks/${id(task)}/needs`),
  /** `quick` reads the day, time, repeat and list out of the words. */
  addTask: (task: { text: string; quick?: boolean; list?: string }) => post<Task>('/api/tasks', { id: newId(), ...task }),
  changeTask: (task: string, changes: Partial<Task> & { due_was?: string | null }) =>
    ask<Task>('PATCH', `/api/tasks/${id(task)}`, { body: changes }),
  untick: (task: string, due: string | null) => post<Task>(`/api/tasks/${id(task)}/untick`, { due }),

  today: (day: string) => get<Today>('/api/today', { day }),
  tick: (key: string, done: boolean, due: string) => post<void>('/api/today/tick', { key, done, due }),
  days: (start: string, days: number) => get<CalendarDays>('/api/calendar/days', { start, days }),
  habits: (since: string) => get<Habit[]>('/api/habits', { since }),
  setHabit: (habit: string, day: string, done: boolean, time?: string) =>
    ask<void>(done ? 'PUT' : 'DELETE', `/api/habits/${id(habit)}/days/${day}`, {
      query: { time },
    }),

  contacts: () => get<Contact[]>('/api/contacts'),
  personRelated: (contact: string) => get<PersonRelated>('/api/contacts/related', { id: contact }),

  inbox: () => get<Inbox>('/api/mail'),
  archive: (threads: string[], batch: string) => post<{ archived: number }>('/api/mail/archive', { threads, batch }),
  unarchive: (batch: string) => post<{ restored: number }>('/api/mail/undo', { batch }),

  plan: (text: string) => post<Plan>('/api/typed/plan', { text }),
  save: (actions: Action[]) => post<Saved>('/api/voice/apply', { actions }),
}

export interface Turn {
  role: 'user' | 'assistant'
  content: string
}

/** The answer to a question, as it is written. */
export async function* answer(question: string, history: Turn[], signal: AbortSignal): AsyncGenerator<AskEvent> {
  const res = await send('POST', '/api/ask', {
    body: { question, history },
    signal,
  })
  if (!res.body) return
  const text = new TextDecoder()
  let buffer = ''
  for await (const piece of res.body) {
    const { events, rest } = readEvents(buffer + text.decode(piece as Uint8Array, { stream: true }))
    buffer = rest
    yield* events as AskEvent[]
  }
}

/** Says what went wrong, with a way to the settings when that is where to put it right. */
export async function say(error: unknown, title = 'Something went wrong') {
  if (error instanceof Error && error.name === 'AbortError') return
  await showToast({
    style: Toast.Style.Failure,
    title,
    message: error instanceof Error ? error.message : String(error),
    primaryAction:
      error instanceof Problem && error.setup
        ? {
            title: 'Open Extension Settings',
            onAction: () => openExtensionPreferences(),
          }
        : undefined,
  })
}

/** Does something with a notice while it's under way. Whether it worked. */
export async function during(doing: string, done: string, work: () => Promise<unknown>, undo?: () => Promise<unknown>): Promise<boolean> {
  const toast = await showToast({ style: Toast.Style.Animated, title: doing })
  try {
    await work()
  } catch (e) {
    await say(e, 'That didn’t work')
    return false
  }
  toast.style = Toast.Style.Success
  toast.title = done
  if (undo)
    toast.primaryAction = {
      title: 'Undo',
      shortcut: { modifiers: ['cmd'], key: 'z' },
      onAction: (t) => {
        void t.hide()
        void undo().catch((e) => say(e, 'Couldn’t undo that'))
      },
    }
  return true
}
