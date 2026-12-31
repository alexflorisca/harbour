import { form, json, query, request, type Task } from '@/api'
import type { EventDraft, Waiting } from '@/module'

export type Box = 'important' | 'new' | 'feed' | 'promo' | 'paper'

/** Places folded at the end of the page, for mail nobody waits for an answer to. */
export const FOLDED = ['feed', 'promo', 'paper'] as const satisfies Box[]
export const isFolded = (box: Box) => (FOLDED as readonly Box[]).includes(box)

export interface Thread {
  id: string
  box: Box
  subject: string
  snippet: string
  sender: string
  address: string
  senders: string[]
  at: string
  count: number
  unread: boolean
  starred: boolean
  answered: boolean
  /** Some message in it carries files. */
  attachments: boolean
  later: boolean
  /** Kept for later until then, and out of the way meanwhile. Null once it's back. */
  until?: string | null
  /** The list's unsubscribe address (https or mailto), for mail from a mailing list. */
  unsubscribe: string | null
  /** Left from Harbour already. */
  unsubscribed: boolean
  /** Which mailing list it's from: the address, with the sender's name where one address sends for many. */
  list?: string
  link: string
  /** The sender's contact photo. */
  photo?: string | null
  /** Which Google account it's in, when several are connected. */
  account?: string | null
  /** The account's id: "main" for the one you sign in with. */
  account_id?: string
  dealt_with: boolean
  /** What a promotion has on offer, in a few words, once the AI has read it. */
  offer?: string | null
  /** The offer's last day (YYYY-MM-DD), when it gives one. */
  ends?: string | null
  ended?: boolean
}

/** A reminder for an email nobody may answer: when it comes back, and whether it has. */
export interface Nudge {
  at: string
  due: boolean
}

/** One of them on the page. `id` is its conversation's. */
export interface NudgeRow extends Nudge {
  id: string
  /** Who it was sent to, by name. */
  to: string
  subject: string
  sent_at: string
  account_id: string
}

/** The last day's unread mail. */
export interface Summary {
  /** The emails that matter, a short line each. */
  points: { text: string; thread_id: string }[]
  /** One line for everything else unread. Empty when there's nothing else. */
  rest: string
  by: 'harbour' | 'claude'
}

export interface Inbox {
  granted: boolean
  /** Which state of the inbox this is, for `changed`. */
  version?: string
  can_act: boolean
  address?: string | null
  refreshed_at?: string | null
  refreshing?: boolean
  /** Inbox messages still being read in. */
  pending?: number
  error?: { text: string; link: string | null; reconnect: boolean } | null
  summary?: Summary
  later?: Thread[]
  /** Kept for later until a day still to come, soonest first. */
  away?: Thread[]
  /** Emails sent with a reminder in case nobody replies. */
  nudges?: NudgeRow[]
  important?: Thread[]
  new?: Thread[]
  feed?: Thread[]
  promo?: Thread[]
  paper?: Thread[]
  dealt_with?: {
    threads: number
    important: number
    new: number
    feed: number
    promo?: number
    paper: number
    older: number
  }
  undo?: boolean
  /** Lists left, and how many of their emails have been kept out of the inbox since. */
  left?: { lists: number; kept: number }
  /** With several Google accounts connected, each one, so the page can show one at a time. Empty with one. */
  accounts?: MailAccount[]
}

export interface MailAccount {
  /** "main" for the account you sign in with. */
  id: string
  address: string
  /** The person's own name for it, such as "Work". Empty until given in Settings. */
  label: string
  /** The summary of this account's mail alone. */
  summary: Summary
  /** Read mail past the window, in this account. */
  older: number
}

/** A mailing list left from Harbour. */
export interface LeftList {
  list: string
  address: string
  sender: string
  at: string
  /** `check`: nothing confirmed it. `other`: one nobody asked to leave, with mail to put back. */
  status: 'done' | 'check' | 'other'
  /** Where to finish by hand, when nothing confirmed it. */
  page: string | null
  /** Emails kept out of the inbox since. */
  kept: number
  kept_at: string | null
}

export const accountName = (a: MailAccount) => a.label || a.address

export const ACCOUNT_KEY = 'harbour.mail.account'
/** The account Email shows alone, as last picked on this device; null for all of them. */
export const chosenAccount = () => localStorage.getItem(ACCOUNT_KEY)

/** The inbox as it looks with one account shown: its conversations, its summary and what's left to clear. */
export function onlyAccount(v: Inbox, id: string | null): Inbox {
  const account = id ? v.accounts?.find((a) => a.id === id) : undefined
  if (!account) return v
  const pick = (ts: Thread[] | undefined) => ts?.filter((t) => t.account_id === id).map((t) => ({ ...t, account: null }))
  const out: Inbox = {
    ...v,
    summary: account.summary,
    later: pick(v.later),
    away: pick(v.away),
    nudges: v.nudges?.filter((n) => n.account_id === id),
    important: pick(v.important),
    new: pick(v.new),
    feed: pick(v.feed),
    promo: pick(v.promo),
    paper: pick(v.paper),
  }
  const dealt = (box: Box) => (out[box] ?? []).filter((t) => t.dealt_with).length
  out.dealt_with = v.dealt_with && {
    threads: [...(out.later ?? []), ...(['important', 'new', ...FOLDED] as Box[]).flatMap((b) => out[b] ?? [])].filter((t) => t.dealt_with)
      .length,
    important: dealt('important'),
    new: dealt('new'),
    feed: dealt('feed'),
    promo: dealt('promo'),
    paper: dealt('paper'),
    older: account.older,
  }
  return out
}

export interface Person {
  /** Empty when only the address is known. */
  name: string
  address: string
}

/** A reply or a forward: which message, the words, and who it goes to. */
export interface Outgoing {
  message: string
  text: string
  to: Person[]
  cc: Person[]
  bcc: Person[]
  /** Bring it back then if nobody has replied. */
  nudge_at: string | null
}

export interface DraftContent {
  /** Which Google account it's sent from; the first one when null. */
  account: string | null
  to: Person[]
  cc: Person[]
  bcc: Person[]
  subject: string
  html: string
  /** Bring it back then if nobody has replied to it. */
  nudge_at: string | null
}

export interface DraftFile {
  id: string
  name: string
  mime: string
  size: number
}

/** A new email being written, kept on Harbour's server until it's sent. */
export interface Draft extends DraftContent {
  id: string
  files: DraftFile[]
  /** `waiting`: sent, but can still be taken back. `failed`: see `error`. */
  status: 'draft' | 'waiting' | 'sending' | 'failed' | 'discarded'
  error: string
  snippet: string
  updated_at: string
}

export interface Drafts {
  drafts: Draft[]
  /** The accounts an email can be sent from. */
  senders: { id: string; address: string; label: string }[]
}

/** The event an email could become, to check before it's added. */
export interface FoundEvent {
  event: EventDraft | null
  /** It holds something the AI may not be shown, so only the subject and written-out dates were used. */
  private: boolean
}

/** The task made from an email. */
export interface MadeTask {
  task: Task
  /** How many were made under it, for an email that asks for several things. */
  under: number
  /** It holds something the AI may not be shown, so the task is only its subject. */
  private: boolean
}

export interface Message {
  id: string
  from: string
  address: string
  to: string
  at: string
  /** The message as plain text, tidied into paragraphs. */
  text: string
  /** The message's own HTML, cleaned: shown in a sandboxed frame. */
  html?: string
  /** Laid out by the sender (a newsletter, a receipt), so it keeps its own colours. */
  designed?: boolean
  /** The calendar file it came with, such as an invitation. */
  calendar?: string | null
  mine: boolean
  unread: boolean
  /** Who a reply to it goes to, and the others on it, for replying to everyone. */
  answer: { to: Person[]; others: Person[] }
  /** Its files, apart from pictures already shown in the message. `url` is on Harbour's server. */
  files: MailFile[]
}

export interface MailFile {
  part_id: string
  name: string
  mime: string
  size: number
  url: string
}

/** Where a conversation is and how it's marked. */
export interface State {
  in_inbox: boolean
  starred: boolean
  trashed: boolean
  spam: boolean
  later: boolean
  until: string | null
  nudge: Nudge | null
  /** The person's own labels on it, by id. */
  labels: string[]
}

export interface Conversation extends State {
  id: string
  subject: string
  messages: Message[]
  /** The mailing list it's from, when it says how to leave it, and whether you have. */
  mailing?: { sender: string; address: string; list: string; left: boolean } | null
  link: string
  can_act: boolean
  /** Whose mailbox it's in, such as "Gmail" or "Outlook". */
  provider?: string
  /** Its emails each sit in one folder, which `labels` names, rather than having any number of labels. */
  folders?: boolean
  /** Which account it's in: "main" for the Google account you sign in with. */
  account_id: string
  /** Someone in it is waiting for a reply, as Contacts says. */
  waiting?: boolean
}

/** An unanswered email, and whether the AI thinks its sender is waiting for a reply. */
export interface Pick {
  id: string
  sender: string
  subject: string
  at: string
  link: string
  /** The first time they've written. */
  new: boolean
  later: boolean
  said: 'yes' | 'no' | 'unsure' | ''
  /** What the email wants, in the AI's words. */
  about: string
  /** Whether they count as waiting: the person's word if they gave it, else the AI's. */
  waiting: boolean
  /** The person has been over it. */
  checked: boolean
}

export interface Picks {
  /** Contacts names who is waiting. */
  shown: boolean
  /** The AI's name, or null without one. */
  ai: string | null
  /** Emails it has still to read. */
  reading: number
  /** Emails kept from it, as private. */
  private: number
  picks: Pick[]
}

/** Where to look in Gmail besides the inbox. */
export type Place = 'all' | 'starred' | 'sent' | 'spam' | 'trash'

export interface Label {
  id: string
  name: string
  account_id: string
  /** Which account it's in, when several are connected. */
  account: string | null
}

export interface Found {
  threads: Thread[]
  /** Why some accounts weren't searched, when others were. */
  unsearched?: string[]
  /** Asks for the page after, when there is one. */
  next: string | null
}

/** What the places are called. Someone writing for the first time is in the main list with everyone else; the server only
 * keeps them apart to know that their mail, once read, is dealt with. */
export const BOX_LABEL: Record<Box, string> = {
  important: 'Main list',
  new: 'Main list',
  feed: 'Newsletters',
  promo: 'Promotions',
  paper: 'Receipts and notices',
}

const thread = (id: string, what: string) => `/api/mail/threads/${encodeURIComponent(id)}/${what}`

/** Long enough for Gmail on a slow day; a connection that died without saying so is then tried again. */
const ARCHIVE_ANSWER_MS = 20_000

/** A reply or a forward, with any files added to it. */
const answer = (kind: 'reply' | 'forward', id: string, body: Outgoing, files: File[]) =>
  request<{ id: string; to: string }>(
    thread(id, files.length ? `${kind}/files` : kind),
    files.length ? form({ body: JSON.stringify(body), file: files }) : json('POST', body),
  )

export const api = {
  inbox: () => request<Inbox>('/api/mail'),
  /** Answers as soon as the inbox is another than this version, or after some seconds if it isn't. */
  changed: (version: string, signal: AbortSignal) => request<{ version: string }>(`/api/mail/changed${query({ since: version })}`, { signal }, 20_000),
  refresh: () => request<{ refreshing: boolean }>('/api/mail/refresh', { method: 'POST' }),
  /** `batch` names the notification this archive belongs to, whose Undo puts back all of it and nothing else.
   *  `account` keeps older read mail to the one account shown. */
  archive: (threads: string[], batch: string, older = false, account: string | null = null) =>
    request<{ archived: number }>(
      '/api/mail/archive',
      json('POST', { threads, batch, older, account }),
      // Older mail can be thousands of messages, which takes as long as it takes.
      older ? undefined : ARCHIVE_ANSWER_MS,
    ),
  archiveDealtWith: (older: boolean, account: string | null = null) =>
    request<{ archived: number }>('/api/mail/archive-dealt-with', json('POST', { older, account })),
  undo: (batch: string) => request<{ restored: number }>('/api/mail/undo', json('POST', { batch })),
  /** Conversations with someone, by any of their addresses, newest first. `next` is the `skip` that carries on. */
  withPerson: (addresses: string[], skip = 0, { few, between = 1, beside }: { few?: number; between?: number; beside?: string } = {}) =>
    request<{ threads: Thread[]; next: number | null }>(
      `/api/mail/with?${new URLSearchParams([...addresses.map((a) => ['address', a]), ['skip', String(skip)], ['between', String(between)], ...(few ? [['limit', String(few)]] : []), ...(beside ? [['beside', beside]] : [])])}`,
    ),
  waiting: () => request<{ people: Waiting[] }>('/api/mail/waiting'),
  picks: () => request<Picks>('/api/mail/waiting/picks'),
  showWaiting: (shown: boolean) => request<void>('/api/mail/waiting/shown', json('PUT', { shown })),
  /** Whether they are waiting for a reply. `checked` when going over what the AI thought. */
  sayWaiting: (id: string, waiting: boolean, checked = false) => request<void>(thread(id, 'waiting'), json('PUT', { waiting, checked })),
  foundEvent: (id: string) => request<FoundEvent>(thread(id, 'event')),
  makeTask: (id: string) => request<MadeTask>(thread(id, 'task'), { method: 'POST' }),
  thread: (id: string) => request<Conversation>(`/api/mail/threads/${encodeURIComponent(id)}`),
  /** The same, before anyone has opened it: it gives way to what someone is waiting for. */
  threadAhead: (id: string) => request<Conversation>(`/api/mail/threads/${encodeURIComponent(id)}?ahead=true`),
  markRead: (id: string, read = true) => request<void>(`/api/mail/threads/${encodeURIComponent(id)}/read`, json('PUT', { read })),
  later: (id: string, later: boolean, until: string | null = null) => request<void>(thread(id, 'later'), json('PUT', { later, until })),
  /** When to bring back an email you sent if nobody has replied; null puts the reminder away. */
  nudge: (id: string, at: string | null) => request<void>(thread(id, 'nudge'), json('PUT', { at })),
  restoreNudge: (id: string) => request<void>(thread(id, 'nudge/restore'), { method: 'POST' }),
  star: (id: string, starred: boolean) => request<void>(thread(id, 'star'), json('PUT', { starred })),
  /** `batch` names the notification whose Undo takes back a move to a folder. */
  setLabels: (id: string, add: string[], remove: string[], batch?: string) =>
    request<void>(thread(id, 'labels'), json('PUT', { add, remove, batch })),
  /** `batch` names the notification whose Undo takes back a move to the trash or spam. */
  move: (id: string, to: 'inbox' | 'trash' | 'spam', batch?: string) => request<void>(thread(id, 'move'), json('POST', { to, batch })),
  labels: (account: string | null) => request<{ labels: Label[] }>(`/api/mail/labels${query({ account: account ?? undefined })}`),
  /** Searches all of Gmail, or one of its places or labels. */
  find: (p: { q: string; place: Place; label?: string; account?: string; after?: string }) => request<Found>(`/api/mail/find${query(p)}`),
  reply: (id: string, body: Outgoing, files: File[] = []) => answer('reply', id, body, files),
  forward: (id: string, body: Outgoing, files: File[] = []) => answer('forward', id, body, files),
  drafts: () => request<Drafts>('/api/mail/drafts'),
  draft: (id: string) => request<Draft>(`/api/mail/drafts/${id}`),
  newDraft: (body: DraftContent) => request<Draft>('/api/mail/drafts', json('POST', body)),
  saveDraft: (id: string, body: DraftContent) => request<Draft>(`/api/mail/drafts/${id}`, json('PUT', body)),
  discardDraft: (id: string) => request<void>(`/api/mail/drafts/${id}`, { method: 'DELETE' }),
  /** Takes back an email sent a moment ago, or a draft just discarded. */
  restoreDraft: (id: string) => request<Draft>(`/api/mail/drafts/${id}/restore`, { method: 'POST' }),
  sendDraft: (id: string) => request<{ to: string }>(`/api/mail/drafts/${id}/send`, { method: 'POST' }),
  attachToDraft: (id: string, file: File) => request<DraftFile>(`/api/mail/drafts/${id}/files`, form({ file })),
  detachFromDraft: (id: string, file: string) => request<void>(`/api/mail/drafts/${id}/files/${file}`, { method: 'DELETE' }),
  /** People to offer while an address is typed. */
  people: (q: string) => request<{ people: Person[] }>(`/api/mail/people?${new URLSearchParams({ q })}`),
  unsubscribe: (id: string) =>
    request<{
      status: 'done' | 'check'
      sender: string
      archived: number
      page: string | null
    }>(`/api/mail/threads/${encodeURIComponent(id)}/unsubscribe`, {
      method: 'POST',
    }),
  left: () => request<{ lists: LeftList[] }>('/api/mail/left'),
  allowList: (list: string) => request<{ restored: number }>('/api/mail/left/allow', json('POST', { list })),
  setBox: (address: string, box: Box | null) => request<void>('/api/mail/senders', json('PUT', { address, box })),
}
