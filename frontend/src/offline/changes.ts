import type { QueryClient } from '@tanstack/react-query'
import { addDays, addMonths, addWeeks, format, getDaysInMonth, parseISO, setDate } from 'date-fns'
import type { Brief, Item, ListItem, ListParams, ListResult, Notebook, Reminder, Task, TaskList } from '../api'
import { parseTask } from '../lib/quickadd'
import { belongs, inOrder, rowOf } from './rows'

/**
 * What a change made with no connection does to the pages, worked out here until the server can. Each function shows
 * the change and returns what the server would have answered. Once the change is sent, the pages load again and the
 * server's own answer replaces this.
 */

const today = () => format(new Date(), 'yyyy-MM-dd')
const now = () => new Date().toISOString().slice(0, 19) + '+00:00'

// --- tasks -------------------------------------------------------------------------------------------------------

/** The date after `due` that a repeating task next comes round, and after today. Matches next_due in quickadd.py. */
export function nextDue(due: string, repeat: string, after = today()): string {
  const day = parseISO(due).getDate()
  let d = parseISO(due)
  do {
    if (repeat === 'wd') {
      do d = addDays(d, 1)
      while (d.getDay() === 0 || d.getDay() === 6)
    } else {
      const n = parseInt(repeat)
      const unit = repeat.slice(-1)
      if (unit === 'd') d = addDays(d, n)
      else if (unit === 'w') d = addWeeks(d, n)
      else {
        const month = addMonths(setDate(d, 1), unit === 'm' ? n : 12 * n)
        d = setDate(month, Math.min(day, getDaysInMonth(month)))
      }
    }
  } while (format(d, 'yyyy-MM-dd') <= after)
  return format(d, 'yyyy-MM-dd')
}

/** Dated tasks soonest first, those with a time before the rest of their day, then by priority, then the newest: the server's order. */
const taskOrder = (a: Task, b: Task) =>
  Number(!a.due) - Number(!b.due) ||
  (a.due ?? '').localeCompare(b.due ?? '') ||
  (a.time ?? '~').localeCompare(b.time ?? '~') ||
  (a.priority || 9) - (b.priority || 9) ||
  b.created_at.localeCompare(a.created_at)

function placeTask(qc: QueryClient, task: Task) {
  for (const [key] of qc.getQueriesData<Task[]>({ queryKey: ['tasks'] })) {
    const [, state, list] = key as [string, string, string | null | undefined]
    if (state !== 'open' && state !== 'done') continue
    const fits = task.done === (state === 'done') && (!list || list.toLowerCase() === task.list?.toLowerCase())
    qc.setQueryData<Task[]>(key, (old) => {
      const rest = old?.filter((t) => t.id !== task.id)
      if (!rest || !fits) return rest
      return state === 'done' ? [task, ...rest] : [...rest, task].sort(taskOrder)
    })
  }
  briefTasks(qc)
}

/** Home's tasks for today follow the open ones. */
function briefTasks(qc: QueryClient) {
  const open = qc.getQueryData<Task[]>(['tasks', 'open', null])
  if (!open) return
  const day = today()
  const now = open.filter((t) => !t.waiting)
  qc.setQueryData<Brief>(['brief'], (b) => b && { ...b, open_tasks: now.length, tasks: now.filter((t) => t.due && t.due <= day) })
}

const findTask = (qc: QueryClient, id: string) =>
  qc
    .getQueriesData<Task[]>({ queryKey: ['tasks'] })
    .flatMap(([key, list]) => (key[1] === 'open' || key[1] === 'done' ? (list ?? []) : []))
    .find((t) => t.id === id)

export type NewTask = {
  text: string
  due?: string | null
  time?: string | null
  repeat?: string | null
  list?: string | null
  item_id?: string | null
  link?: string | null
  link_title?: string | null
  priority?: number
  parent_id?: string | null
  quick?: boolean
}

/** When a new task is for, worked out as it's written: "tomorrow" sent two days later is another day. */
export function whenNow(t: NewTask): Pick<NewTask, 'due' | 'time'> {
  const read = t.quick ? parseTask(t.text, new Date()) : null
  return { due: t.due ?? read?.due ?? (t.repeat || read?.repeat ? today() : t.due), time: t.time ?? read?.time ?? t.time }
}

export function taskAdded(qc: QueryClient, id: string, t: NewTask): Task {
  const lists = qc.getQueryData<TaskList[]>(['tasks', 'lists']) ?? []
  const shopping = lists.find((l) => l.shopping)?.name
  const read = t.quick ? parseTask(t.text, new Date(), { known: lists.map((l) => l.name), shopping }) : null
  const repeat = t.repeat ?? read?.repeat ?? null
  const parent = t.parent_id ? findTask(qc, t.parent_id) : undefined
  const task: Task = {
    id,
    text: read?.text ?? t.text,
    due: t.due ?? read?.due ?? (repeat ? today() : null),
    time: t.time ?? read?.time ?? null,
    repeat,
    list: parent ? parent.list : (t.list ?? read?.list ?? null),
    done: false,
    done_at: null,
    item_id: t.item_id ?? null,
    item_title: t.item_id ? (qc.getQueryData<Item>(['item', t.item_id])?.title ?? null) : null,
    link: t.link ?? null,
    link_title: t.link_title ?? null,
    priority: t.priority || read?.priority || 0,
    parent_id: t.parent_id ?? null,
    created_at: now(),
    updated_at: now(),
  }
  placeTask(qc, task)
  return task
}

export function taskChanged(
  qc: QueryClient,
  id: string,
  { waiting_until, kept: _, ...changes }: Partial<Task> & { waiting_until?: string | null; kept?: true },
): Task {
  const task = { ...(findTask(qc, id) ?? ({ id } as Task)), ...changes }
  if (waiting_until !== undefined) {
    const { who, link, subject } = task.waiting ?? task.asks ?? { who: '', link: null, subject: '' }
    task.waiting = waiting_until ? { who, link, subject, until: waiting_until } : null
    task.asks = null
  }
  // Who it names is the server's to say, and the places it said are for the old words.
  if (changes.text !== undefined) delete task.mentions
  if (changes.done && task.repeat) {
    task.done = false
    task.due = nextDue(task.due ?? today(), task.repeat)
  } else if (changes.done !== undefined) {
    task.done_at = changes.done ? now() : null
  }
  // A time is on a day: without one it goes too, and given on its own it's for today.
  if (!task.due) {
    if (changes.due === undefined && task.time) task.due = today()
    else task.time = null
  }
  if (!task.text) return task // not a task the pages have
  placeTask(qc, task)
  // What is under it is finished with it, and goes to another list with it.
  const along = { ...(task.done && { done: true, done_at: task.done_at }), ...(changes.list !== undefined && { list: changes.list }) }
  if (Object.keys(along).length) {
    for (const sub of qc.getQueryData<Task[]>(['tasks', 'open', null])?.filter((t) => t.parent_id === id) ?? [])
      placeTask(qc, { ...sub, ...along })
  }
  return task
}

export function taskUnticked(qc: QueryClient, id: string, due: string | null): Task {
  const old = findTask(qc, id)
  if (!old) return { id, due, done: false } as Task // not a task the pages have
  const task = old.done ? { ...old, done: false, done_at: null } : old.repeat ? { ...old, due } : old
  if (old.done) {
    // What was finished along with it shares its time.
    for (const sub of qc.getQueryData<Task[]>(['tasks', 'done', null])?.filter((t) => t.parent_id === id && t.done_at === old.done_at) ??
      [])
      placeTask(qc, { ...sub, done: false, done_at: null })
  }
  placeTask(qc, task)
  return task
}

export function taskDeleted(qc: QueryClient, id: string) {
  for (const [key] of qc.getQueriesData<Task[]>({ queryKey: ['tasks'] })) {
    if (key[1] === 'open' || key[1] === 'done') qc.setQueryData<Task[]>(key, (old) => old?.filter((t) => t.id !== id && t.parent_id !== id))
  }
  briefTasks(qc)
}

// --- notes -------------------------------------------------------------------------------------------------------

const textOf = (html: string) =>
  new DOMParser()
    .parseFromString(html.replace(/<\/(p|h\d|li|div|tr)>|<br\s*\/?>/gi, '$&\n'), 'text/html')
    .body.textContent!.replace(/[ \t\u00a0]+/g, ' ')
    .replace(/\s*\n\s*/g, '\n')
    .trim()

/** Puts a note's row where it now belongs in the lists on the device, or takes it out of them. */
function placeRow(qc: QueryClient, row: ListItem, gone = false) {
  for (const [key, list] of qc.getQueriesData<ListResult>({ queryKey: ['items'] })) {
    if (!Array.isArray(list?.items)) continue
    const params: ListParams | null =
      key[1] === 'sidebar-pinned' ? { pinned: true } : typeof key[1] === 'object' && key.length === 2 ? (key[1] as ListParams) : null
    const had = list.items.some((r) => r.id === row.id)
    const rest = list.items.filter((r) => r.id !== row.id)
    if (gone || !params || params.q || params.trashed) {
      if (had)
        qc.setQueryData(key, {
          ...list,
          items: gone ? rest : list.items.map((r) => (r.id === row.id ? { ...r, ...row, snippet: r.snippet } : r)),
        })
    } else if (belongs(row, params)) {
      qc.setQueryData(key, { ...list, items: inOrder([...rest, row], params) })
    } else if (had) {
      qc.setQueryData(key, { ...list, items: rest })
    }
  }
}

const notebookName = (qc: QueryClient, id: string | null) =>
  (id && qc.getQueryData<Notebook[]>(['notebooks'])?.find((n) => n.id === id)?.name) || null

export type NewNote = { title?: string; body_html?: string; notebook_id?: string | null; tags?: string[] }

export function noteCreated(qc: QueryClient, id: string, n: NewNote): Item {
  const text = textOf(n.body_html ?? '')
  const item: Item = {
    id,
    kind: 'note',
    title: n.title ?? '',
    icon: '',
    title_is_auto: false,
    body_html: n.body_html ?? '',
    // Not a version the server knows. The first save goes without one: see noteChanged.
    body_version: '',
    body_text: text,
    preview: text.slice(0, 200),
    extracted_text: '',
    extracted_markdown: '',
    summary: '',
    notebook_id: n.notebook_id ?? null,
    notebook_name: notebookName(qc, n.notebook_id ?? null),
    source: 'manual',
    status: 'ready',
    error: null,
    pinned: false,
    organised: false,
    created_at: now(),
    updated_at: now(),
    trashed_at: null,
    tags: n.tags ?? [],
    files: [],
    drive: null,
    email: null,
    reminders: [],
    backlinks: [],
  }
  qc.setQueryData(['item', id], item)
  placeRow(qc, rowOf(item))
  return item
}

export function noteChanged(qc: QueryClient, id: string, { ...changes }: Partial<Item> & { base_version?: string }): Item {
  delete changes.base_version
  const old = qc.getQueryData<Item>(['item', id])
  const item = { ...(old ?? ({ id, tags: [], files: [] } as unknown as Item)), ...changes, updated_at: now() }
  if (changes.notebook_id !== undefined) {
    item.notebook_id = changes.notebook_id || null
    item.notebook_name = notebookName(qc, item.notebook_id)
  }
  if (changes.body_html !== undefined) {
    item.body_text = textOf(changes.body_html)
    item.preview = item.body_text.slice(0, 200)
  }
  if (!old) return item // not a note the device has
  qc.setQueryData(['item', id], item)
  placeRow(qc, rowOf(item))
  return item
}

export function noteTrashed(qc: QueryClient, id: string) {
  placeRow(qc, { id } as ListItem, true)
  qc.setQueryData<Item>(['item', id], (old) => old && { ...old, trashed_at: now() })
}

export function noteRestored(qc: QueryClient, id: string) {
  const old = qc.getQueryData<Item>(['item', id])
  if (!old) return
  qc.setQueryData<Item>(['item', id], { ...old, trashed_at: null })
  placeRow(qc, rowOf(old))
}

// --- reminders ---------------------------------------------------------------------------------------------------

function eachReminders(qc: QueryClient, itemId: string | undefined, change: (list: Reminder[]) => Reminder[]) {
  qc.setQueriesData<Reminder[]>({ queryKey: ['reminders'] }, (list) => list && change(list))
  qc.setQueryData<Brief>(['brief'], (b) => b && { ...b, reminders: change(b.reminders) })
  if (itemId) qc.setQueryData<Item>(['item', itemId], (i) => i && { ...i, reminders: change(i.reminders ?? []) })
}

const findReminder = (qc: QueryClient, id: string) =>
  [
    ...qc.getQueriesData<Reminder[]>({ queryKey: ['reminders'] }).flatMap(([, list]) => list ?? []),
    ...qc.getQueriesData<Item>({ queryKey: ['item'] }).flatMap(([key, item]) => (key.length === 2 ? (item?.reminders ?? []) : [])),
  ].find((r) => r.id === id)

const byDue = (a: Reminder, b: Reminder) => a.due.localeCompare(b.due)

export function reminderAdded(qc: QueryClient, id: string, itemId: string, due: string, text: string): Reminder {
  const item = qc.getQueryData<Item>(['item', itemId])
  const reminder: Reminder = {
    id,
    item_id: itemId,
    due,
    text: text.trim(),
    done: false,
    source: 'manual',
    created_at: now(),
    item_title: item?.title ?? '',
    item_kind: item?.kind ?? 'note',
    item_source: item?.source ?? null,
    event: false,
    time: null,
  }
  eachReminders(qc, itemId, (list) => [...list, reminder].sort(byDue))
  return reminder
}

export function reminderChanged(qc: QueryClient, id: string, changes: Partial<Pick<Reminder, 'done' | 'due' | 'text'>>): Reminder {
  const old = findReminder(qc, id)
  const next = { ...(old ?? ({ id } as Reminder)), ...changes }
  eachReminders(qc, old?.item_id, (list) => list.map((r) => (r.id === id ? { ...r, ...changes } : r)).sort(byDue))
  return next
}

export const reminderDeleted = (qc: QueryClient, id: string) =>
  eachReminders(qc, findReminder(qc, id)?.item_id, (list) => list.filter((r) => r.id !== id))
