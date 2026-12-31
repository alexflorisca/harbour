/** What the server sends, as far as the commands use it. frontend/src/api/types.ts has the whole of it. */

export interface Item {
  id: string
  kind: 'note' | 'document' | 'audio'
  title: string
  icon: string
  notebook_name: string | null
  source: string
  created_at: string
  updated_at: string
  preview: string
  snippet: string | null
  tags: string[]
  email: { link: string; from: string } | null
  drive: { id: string } | null
}

export interface Found {
  items: Item[]
  hit_markers: [string, string]
  corrected: string | null
}

/** An event, task, person or something a module keeps that matched a search. */
export interface FoundRecord {
  kind: string
  id: string
  title: string
  date: string | null
  link: string | null
}

export interface Task {
  id: string
  text: string
  due: string | null
  time: string | null
  repeat: string | null
  list: string | null
  done: boolean
  priority: number
  parent_id: string | null
  shared_by?: string | null
  aisle?: { at: number; name: string; thing: string }
  already?: boolean
  added_to?: boolean
}

export interface TaskList {
  name: string
  open: number
  shopping?: boolean
}

interface NeededEmail {
  title: string
  from: string
  at: string
  link: string
}

export interface TaskNeeds {
  people: { id: string; name: string; phones: string[] }[]
  organisations: { name: string; phone: string }[]
  emails: NeededEmail[]
  files: NeededEmail[]
  notes: Item[]
}

export interface CalendarEvent {
  id: string
  title: string
  all_day: boolean
  start: string
  end: string
  location: string | null
  call_url?: string | null
  attendees?: string[]
  account_id?: string
  /** Set on a booking read from an email. */
  item_id?: string
}

export interface CalendarDays {
  connected: boolean
  error?: string
  days: { day: string; events: CalendarEvent[] }[]
}

/** Something to do today: a task (`t:…`) or a reminder (`r:…`). */
export interface Thing {
  key: string
  text: string
  due: string
  time: string | null
  priority: number
  open: string
}

export interface Today {
  days: Record<string, { count: number; things: Thing[] }>
}

export type Part = 'morning' | 'afternoon' | 'evening'

export interface Habit {
  id: string
  name: string
  cue: string
  per_week: number
  time: string
  days: string[]
  parts?: Record<string, Part[]>
}

export interface Contact {
  id: string
  name: string
  org?: string | null
  title?: string | null
  /** Comma-separated. */
  phones?: string | null
  emails: string[]
}

export interface PersonRelated {
  events: Pick<CalendarEvent, 'id' | 'account_id' | 'title' | 'start' | 'all_day'>[]
  tasks: Task[]
  notes: Item[]
}

export interface Notebook {
  id: string
  name: string
}

export interface NoteRef {
  id: string
  title: string
}

export interface Kind {
  kind: string
  label: string
}

/** Something asked for in plain words, to check before it is saved. What isn't named here goes back as it came. */
export interface Action {
  type: 'task' | 'note' | 'module'
  text: string
  kind?: string
  label?: string
  detail?: string
  title?: string
  due?: string | null
  time?: string | null
  repeat?: string | null
  list?: string | null
  priority?: number
  into?: NoteRef | null
  options?: NoteRef[]
  [more: string]: unknown
}

export interface Plan {
  actions: Action[]
  question?: boolean
  by_rules?: string
  kinds?: Kind[]
  notes?: NoteRef[]
}

export interface Saved {
  tasks: Task[]
  notes: NoteRef[]
  added: NoteRef[]
  others: { kind: string; label: string; open?: string }[]
  failed: string[]
}

export interface AskSource {
  n: number
  id: string
  title: string
  kind: string
  source: string
  created_at: string
  link?: string | null
}

export type AskEvent =
  | { type: 'status'; data: { step: string } }
  | { type: 'actions'; data: Plan }
  | { type: 'plan'; data: string[] }
  | { type: 'sources' | 'kept'; data: AskSource[] }
  | { type: 'text'; data: string }
  | { type: 'done'; data: { cited: number[] } }
  | { type: 'error'; data: { message: string } }

export interface Thread {
  id: string
  subject: string
  snippet: string
  sender: string
  at: string
  count: number
  unread: boolean
  starred: boolean
  account?: string | null
  offer?: string | null
}

export interface Inbox {
  granted: boolean
  can_act: boolean
  error?: { text: string } | null
  later?: Thread[]
  important?: Thread[]
  new?: Thread[]
  feed?: Thread[]
  promo?: Thread[]
  paper?: Thread[]
}

/** What is in use on this Harbour. */
export interface About {
  modules_off: string[]
  ask: boolean
}
