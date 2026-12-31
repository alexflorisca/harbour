/** Typed client for the Harbour REST API. Every UI call goes through here so other clients can mirror it. */

import * as offline from '../offline/changes'
import { newId } from '../lib/newId'
import { queryClient, sendOrKeep } from '../offline/outbox'
import { failure, form, json, query, request, send } from './client'
import { driveContentUrl } from './urls'
import type {
  AppKey,
  ActionItem,
  AiSettings,
  Alert,
  AutoTags,
  Brief,
  Heard,
  BulkAction,
  CalendarEvent,
  Capabilities,
  ClaudeApp,
  ClaudeAsked,
  ClipResult,
  Connections,
  Contact,
  ContactsStatus,
  PhoneContact,
  ShownPhone,
  DriveFile,
  DriveFolder,
  DriveListed,
  DriveName,
  DriveRole,
  DriveSharing,
  DriveStatus,
  DuplicateGroup,
  EntityPage,
  FoundRecord,
  GmailStatus,
  ImapAccount,
  MailAccount,
  MailProvider,
  OutlookSignIn,
  GoogleAccount,
  GoogleService,
  Item,
  Job,
  ImportRun,
  JobsSummary,
  Kind,
  ListItem,
  ListParams,
  ListPerson,
  ListResult,
  Meeting,
  Mentionable,
  Notebook,
  OfflineNotes,
  PageTasks,
  OwnPerson,
  MadeFromEmail,
  PersonRelated,
  People,
  ReceiptIn,
  Reminder,
  Revision,
  SavedSearch,
  SidebarLayout,
  HomeButtons,
  Units,
  Stats,
  Suggestions,
  Tag,
  Task,
  TaskList,
  TaskNeeds,
  TodayOrder,
  NoteRef,
  SpokenKind,
  TypedPlan,
  VoiceAction,
} from './types'

export * from './types'
export * from './urls'
export { ask } from './ask'
export { ApiError, form, json, passing, query, request } from './client'

type Attached = { id: string; filename: string; mime: string; url: string }

let lastWarm = 0

export const api = {
  capabilities: () => request<Capabilities>('/api/settings'),
  /** What the export can hold. */
  exportParts: () => request<{ id: string; label: string; holds: string }[]>('/api/export/parts'),
  markWelcomed: () => request<void>('/api/settings/welcomed', { method: 'POST' }),
  voiceWarm: (planning = true) => request<void>(`/api/voice/warm?planning=${planning}`, { method: 'POST' }),
  /** The part of a recording from `start` bytes in, for the server to add to what it has. Without `planning` it is
   * only written down, not searched for tasks and notes. */
  voiceListen: (session: string, piece: Blob, { start = 0, final = false, planning = true } = {}) =>
    request<Heard & { planning: boolean; received: number }>(
      '/api/voice/listen',
      form({
        session,
        start: String(start),
        final: String(final),
        planning: String(planning),
        file: new File([piece], 'piece', { type: piece.type }),
      }),
    ),
  /** What is asked for in plain words, read by the AI, to check and then save with voiceApply. */
  /** Quick add is open, so the AI can start before there is anything to ask it. */
  typedReady: () => request<void>('/api/typed/ready', { method: 'POST' }),
  typedPlan: (text: string, spoken: boolean) => request<TypedPlan>('/api/typed/plan', json('POST', { text, spoken })),
  /** The tasks on a photo or scan of a handwritten list, to check and then save with voiceApply. */
  scanTasks: (file: File) => request<{ text: string; actions: VoiceAction[] }>('/api/tasks/scan', form({ file })),
  /** Whether a page just added is a to-do list, or has things to do on it. */
  thingsToDo: (id: string, scanned: boolean) =>
    request<PageTasks>(`/api/items/${id}/things-to-do${query({ scanned: scanned || undefined })}`, { method: 'POST' }),
  voiceApply: (actions: VoiceAction[]) =>
    request<{ tasks: Task[]; notes: Item[]; added?: NoteRef[]; others?: (SpokenKind & { open?: string })[]; failed: string[] }>(
      '/api/voice/apply',
      json('POST', { actions }),
    ),
  stats: () => request<Stats>('/api/stats'),
  tasks: (done = false, list?: string) => request<Task[]>(`/api/tasks${query({ done: done || undefined, list })}`),
  /** The one old task to ask about today: whether it's still wanted. */
  oldTask: () => request<{ id: string; since: string } | null>('/api/tasks/old'),
  /** What the AI would break a task into. Empty when it can't say. */
  taskSteps: (id: string) => request<{ steps: string[] }>(`/api/tasks/${id}/steps`, { method: 'POST' }),
  taskLists: () => request<TaskList[]>('/api/tasks/lists'),
  listPeople: (list: string) => request<ListPerson[]>(`/api/tasks/lists/people${query({ list })}`),
  shareList: (list: string, email: string) => request<void>('/api/tasks/lists/share', json('POST', { list, email })),
  unshareList: (list: string, email: string) => request<void>('/api/tasks/lists/unshare', json('POST', { list, email })),
  /** Stops seeing a list someone else shared. */
  leaveList: (list: string) => request<void>('/api/tasks/lists/leave', json('POST', { list })),
  // Changes made through sendOrKeep work with no connection: they show at once and are sent later.
  addTask: (t: offline.NewTask) => {
    const id = newId()
    return sendOrKeep<Task>(
      { method: 'POST', path: '/api/tasks', body: { ...t, id, ...offline.whenNow(t) }, what: `Add “${t.text}”` },
      () => offline.taskAdded(queryClient(), id, t),
    )
  },
  /** `waiting_until` sets a task aside until that day or a reply; null brings it back, or answers what it asked. `kept`
   * says the person still wants a task as it is, so it isn't asked about for a while. */
  updateTask: (
    id: string,
    changes: Partial<Pick<Task, 'text' | 'due' | 'time' | 'repeat' | 'list' | 'done' | 'priority' | 'parent_id' | 'put_off'>> & {
      waiting_until?: string | null
      kept?: true
    },
  ) =>
    sendOrKeep<Task>({ method: 'PATCH', path: `/api/tasks/${id}`, body: changes, what: 'Change a task' }, () =>
      offline.taskChanged(queryClient(), id, changes),
    ),
  /** Ticks a task off. `due` is the date it shows: a repeating one someone else has just ticked isn't moved on twice. */
  tickTask: (id: string, due: string | null) =>
    sendOrKeep<Task>({ method: 'PATCH', path: `/api/tasks/${id}`, body: { done: true, due_was: due }, what: 'Tick a task' }, () =>
      offline.taskChanged(queryClient(), id, { done: true }),
    ),
  /** The people, emails, files and notes that help get it done. */
  taskNeeds: (id: string) => request<TaskNeeds>(`/api/tasks/${id}/needs`),
  /** Takes back a tick. `due` is the date the task had before it: a repeating one has moved on to its next. */
  untickTask: (id: string, due: string | null) =>
    sendOrKeep<Task>({ method: 'POST', path: `/api/tasks/${id}/untick`, body: { due }, what: 'Undo ticking a task' }, () =>
      offline.taskUnticked(queryClient(), id, due),
    ),
  deleteTask: (id: string) =>
    sendOrKeep<void>({ method: 'DELETE', path: `/api/tasks/${id}`, what: 'Delete a task' }, () => offline.taskDeleted(queryClient(), id)),
  clearDoneTasks: () => request<{ deleted: number }>('/api/tasks/clear-done', { method: 'POST' }),
  addSampleNotes: () => request<{ added: number }>('/api/demo', { method: 'POST' }),
  pdfFind: (fileId: string, q: string) => request<{ pages: number[] }>(`/api/files/${fileId}/find${query({ q })}`),
  pageCount: (fileId: string) => request<{ count: number }>(`/api/files/${fileId}/pages`),
  login: (token: string) => request<{ ok: boolean }>('/api/auth/check', json('POST', { token })),
  /** How this server is signed in to: with Google, an access token, or not at all. */
  health: () => request<{ ok: boolean; sign_in: 'google' | 'token' | null }>('/api/health'),
  /** For the phone app: Google's address to open in the phone's browser, and a secret to wait for the result with. `app` is
   * the kind of app this is, if the browser can bring it back with the code. */
  startPhoneSignIn: (app?: 'phone' | 'computer') =>
    request<{ url: string; poll: string }>(`/api/auth/google${query({ poll: 'true', app })}`),
  /** `ready` once the phone's browser shows the code to type into the app. */
  phoneSignInStatus: (secret: string) => request<{ ready: boolean; error: string | null }>(`/api/auth/google/poll${query({ secret })}`),
  enterSignInCode: (secret: string, code: string) => request<{ ok: boolean }>('/api/auth/google/code', json('POST', { secret, code })),
  signOut: () => request<void>('/api/auth/signout', { method: 'POST' }),
  people: () => request<People>('/api/accounts'),
  invite: (email: string) => request<void>('/api/accounts/invites', json('POST', { email })),
  cancelInvite: (email: string) => request<void>(`/api/accounts/invites/${encodeURIComponent(email)}`, { method: 'DELETE' }),
  removePerson: (id: string) => request<void>(`/api/accounts/users/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  list: (p: ListParams, signal?: AbortSignal) => request<ListResult>(`/api/items${query({ ...p })}`, { signal }),
  /** Recent and pinned notes in full, for reading with no connection; `have` is the version of each already here. */
  offlineNotes: (have: Record<string, string>) => request<OfflineNotes>('/api/offline/notes', json('POST', { have })),
  get: (id: string) => request<Item>(`/api/items/${id}`),
  /** The items whose title or text was changed most recently, on any device. */
  edited: (limit = 5) => request<{ id: string; title: string; kind: Kind; source: string }[]>(`/api/items/edited?limit=${limit}`),
  reminders: (includeDone = false) => request<Reminder[]>(`/api/reminders${query({ include_done: includeDone || undefined })}`),
  addReminder: (itemId: string, due: string, text: string) => {
    const id = newId()
    return sendOrKeep<Reminder>(
      { method: 'POST', path: `/api/items/${itemId}/reminders`, body: { id, due, text }, what: `Add the reminder “${text}”` },
      () => offline.reminderAdded(queryClient(), id, itemId, due, text),
    )
  },
  updateReminder: (id: string, changes: Partial<Pick<Reminder, 'done' | 'due' | 'text'>>) =>
    sendOrKeep<Reminder>({ method: 'PATCH', path: `/api/reminders/${id}`, body: changes, what: 'Change a reminder' }, () =>
      offline.reminderChanged(queryClient(), id, changes),
    ),
  deleteReminder: (id: string) =>
    sendOrKeep<void>({ method: 'DELETE', path: `/api/reminders/${id}`, what: 'Delete a reminder' }, () =>
      offline.reminderDeleted(queryClient(), id),
    ),
  /** `account` is which Google account's calendar, when there are several. */
  reminderToCalendar: (id: string, account?: string) =>
    request<Reminder>(`/api/reminders/${id}/calendar${query({ account })}`, { method: 'POST' }),
  calendarTomorrow: () => request<{ connected: boolean; events: CalendarEvent[]; error?: string }>('/api/calendar/tomorrow'),
  calendarToday: () => request<{ version?: string; connected: boolean; events: CalendarEvent[]; error?: string }>('/api/calendar/today'),
  claudeApp: () => request<ClaudeApp>('/api/claude'),
  answerClaude: (asked: ClaudeAsked) => request<{ go: string }>('/api/claude/answer', json('POST', asked)),
  appKeys: () => request<AppKey[]>('/api/keys'),
  makeAppKey: (name: string) => request<{ key: string }>('/api/keys', json('POST', { name })),
  removeAppKey: (id: string) => request<void>(`/api/keys/${id}`, { method: 'DELETE' }),
  disconnectClaude: (id: string) => request<void>(`/api/claude/links/${id}`, { method: 'DELETE' }),
  calendarFeed: () => request<{ url: string }>('/api/reminders/feed'),
  revisions: (id: string) => request<Revision[]>(`/api/items/${id}/revisions`),
  revision: (id: string, rev: number) => request<Revision & { body_html: string; body_text: string }>(`/api/items/${id}/revisions/${rev}`),
  restoreRevision: (id: string, rev: number) => request<Item>(`/api/items/${id}/revisions/${rev}/restore`, { method: 'POST' }),
  jobsSummary: () => request<JobsSummary>('/api/jobs/summary'),
  searches: () => request<SavedSearch[]>('/api/searches'),
  saveSearch: (name: string, query: string) => request<SavedSearch>('/api/searches', json('POST', { name, query })),
  deleteSearch: (id: string) => request<void>(`/api/searches/${id}`, { method: 'DELETE' }),
  bulk: (body: { ids: string[]; action: BulkAction; notebook_id?: string | null; tag?: string }) =>
    request<{ count: number }>('/api/items/bulk', json('POST', body)),
  clip: (body: { url: string; title?: string; selection?: string; html?: string; notebook_id?: string; tags?: string[] }) =>
    request<ClipResult>('/api/clip', json('POST', body)),
  /** What an address leads to, before saving it: a page's title, or a file's name and size. */
  clipLook: (url: string) => request<{ title: string; file: string | null; size: number | null }>('/api/clip/look', json('POST', { url })),
  newReceipt: () => request<Item>('/api/receipts', { method: 'POST' }),
  makeReceipt: (id: string) => request<Item>(`/api/items/${id}/receipt`, { method: 'POST' }),
  saveReceipt: (id: string, receipt: ReceiptIn) => request<Item>(`/api/items/${id}/receipt`, json('PUT', receipt)),
  brief: () => request<Brief>('/api/brief'),
  todayOrder: () => request<TodayOrder>('/api/today-order'),
  aiSettings: () => request<AiSettings>('/api/settings/ai'),
  setAi: (body: { provider: string; model?: string; api_key?: string; base_url?: string }) =>
    request<AiSettings>('/api/settings/ai', json('PUT', body)),
  aiModels: (provider: string) =>
    request<{ models: string[]; error?: string }>(`/api/settings/ai/models?provider=${encodeURIComponent(provider)}`),
  testAi: () => request<{ ok: boolean; message: string }>('/api/settings/ai/test', { method: 'POST' }),
  setModuleOn: (name: string, on: boolean) =>
    request<{ modules_off: string[] }>(`/api/settings/modules/${encodeURIComponent(name)}`, json('PUT', { on })),
  setUnits: (units: Units) => request<{ units: Units }>('/api/settings/units', json('PUT', { units })),
  setShortcuts: (keys: Record<string, string[]>) =>
    request<{ shortcuts: Record<string, string[]> | null }>('/api/settings/shortcuts', json('PUT', { keys })),
  setSidebarLayout: (layout: SidebarLayout) => request<{ sidebar: SidebarLayout | null }>('/api/settings/sidebar', json('PUT', layout)),
  setHomeButtons: (buttons: HomeButtons) => request<{ home_buttons: HomeButtons | null }>('/api/settings/home-buttons', json('PUT', buttons)),
  setTodayOrder: (o: { day: string; keys: string[] }) =>
    sendOrKeep<TodayOrder>({ method: 'PUT', path: '/api/today-order', body: o, what: 'Reorder today' }, () => o),
  duplicates: () => request<DuplicateGroup[]>('/api/duplicates'),
  dismissDuplicates: (ids: string[]) => request<void>('/api/duplicates/dismiss', json('POST', { ids })),
  related: (id: string) => request<(ListItem & { score: number })[]>(`/api/items/${id}/related`),
  connections: (id: string) => request<Connections>(`/api/items/${id}/connections`),
  writtenBefore: (id: string) => request<(ListItem & { score: number })[]>(`/api/items/${id}/written-before`),
  entity: (id: string) => request<EntityPage>(`/api/entities/${id}`),
  hideEntity: (id: string, hidden: boolean) => request<void>(`/api/entities/${id}`, json('PATCH', { hidden })),
  autoTags: () => request<AutoTags>('/api/auto-tags'),
  setAutoTags: (on: boolean) => request<AutoTags>('/api/auto-tags', json('PUT', { on })),
  addAutoTag: (name: string) => request<AutoTags>('/api/auto-tags', json('POST', { name })),
  removeAutoTag: (id: string) => request<AutoTags>(`/api/auto-tags/${id}`, { method: 'DELETE' }),
  /** Off one note, for good. */
  takeOffAutoTag: (itemId: string, name: string) => request<void>(`/api/items/${itemId}/auto-tags${query({ name })}`, { method: 'DELETE' }),
  suggestions: (id: string) => request<Suggestions>(`/api/items/${id}/suggestions`),
  unfiled: () => request<(Suggestions & { item: ListItem })[]>('/api/suggestions'),
  suggestedNotebooks: () => request<{ name: string; items: ListItem[] }[]>('/api/suggestions/notebooks'),
  createNote: (body: offline.NewNote) => {
    const id = newId()
    return sendOrKeep<Item>({ method: 'POST', path: '/api/items', body: { ...body, id }, what: `Create “${body.title || 'a note'}”` }, () =>
      offline.noteCreated(queryClient(), id, body),
    )
  },
  update: (
    id: string,
    changes: Partial<Pick<Item, 'title' | 'icon' | 'body_html' | 'notebook_id' | 'pinned' | 'summary' | 'tags'>> & {
      base_version?: string
    },
  ) =>
    sendOrKeep<Item>({ method: 'PATCH', path: `/api/items/${id}`, body: changes, what: 'Change a note' }, () =>
      offline.noteChanged(queryClient(), id, changes),
    ),
  trash: (id: string) =>
    sendOrKeep<void>({ method: 'DELETE', path: `/api/items/${id}`, what: 'Move a note to the trash' }, () =>
      offline.noteTrashed(queryClient(), id),
    ),
  deleteForever: (id: string) => request<void>(`/api/items/${id}?permanent=true`, { method: 'DELETE' }),
  restore: (id: string) =>
    sendOrKeep<void>({ method: 'POST', path: `/api/items/${id}/restore`, what: 'Restore a note' }, () =>
      offline.noteRestored(queryClient(), id),
    ),
  /** Deletes the note if it has nothing in it; the server decides, and says whether it did. */
  discardIfEmpty: (id: string) =>
    sendOrKeep<{ discarded: boolean }>({ method: 'POST', path: `/api/items/${id}/discard-if-empty`, what: 'Tidy an empty note' }, () => {
      offline.noteTrashed(queryClient(), id)
      return { discarded: true }
    }),
  /** Wakes the search models, which go idle within seconds. Safe to call on every keystroke: it sends at most one request every few seconds. */
  warmSearch: () => {
    if (Date.now() - lastWarm < 4000) return
    lastWarm = Date.now()
    void request<void>('/api/search/warm', { method: 'POST' }).catch(() => {})
  },
  searchRecords: (q: string, signal?: AbortSignal) => request<FoundRecord[]>(`/api/search/records${query({ q })}`, { signal }),
  /** Tells the server which result was opened for a search, so it ranks first next time. */
  searchOpened: (q: string, itemId: string) => request<void>('/api/search/opened', json('POST', { q, item_id: itemId })).catch(() => {}),
  emptyTrash: () => request<void>('/api/trash', { method: 'DELETE' }),
  organise: (id: string) => request<void>(`/api/items/${id}/organise`, { method: 'POST' }),
  summarise: (id: string) => request<Item>(`/api/items/${id}/summarise`, { method: 'POST' }),
  reprocess: (id: string) => request<void>(`/api/items/${id}/reprocess`, { method: 'POST' }),

  /** No ids means the files are kept on the device, to be sent once Harbour can be reached. */
  upload: (files: File[], opts: { notebook_id?: string | null; tags?: string[] } = {}) =>
    sendOrKeep<{ ids: string[] }>(
      {
        method: 'POST',
        path: '/api/upload',
        body: { notebook_id: opts.notebook_id || undefined, tags: opts.tags?.join(',') || undefined },
        files: { field: 'files', files },
        what: `Add ${files.map((f) => f.name).join(', ')}`,
      },
      () => ({ ids: [] }),
    ),
  /** What this phone should alert about, with the day's summary at `morning` and without the kinds in `skip`. */
  alerts: (morning: string, skip: string[]) =>
    request<{ alerts: Alert[] }>(`/api/alerts${query({ morning, skip: skip.join(',') || undefined })}`),
  /** Meetings that haven't ended, from today for `days` days. */
  /** The action items in a meeting's note still to be made into tasks or events. */
  meetingToDo: (id: string) => request<{ actions: ActionItem[] }>(`/api/meetings/${id}/to-do`),
  meetingDealtWith: (id: string, keys: string[]) => request<void>(`/api/meetings/${id}/to-do/dealt-with`, json('POST', { keys })),
  meetingsToday: (days = 1) => request<{ meetings: Meeting[] }>(`/api/meetings/today?days=${days}`),
  /** The ids of the events to transcribe when they start. */
  meetingsPlanned: () => request<{ events: string[] }>('/api/meetings/planned'),
  planMeeting: (event_id: string, on: boolean) => request<{ events: string[] }>('/api/meetings/planned', json('PUT', { event_id, on })),
  /** A note for a meeting, to write in while it's recorded. */
  newMeeting: (body: { title?: string; event?: CalendarEvent | null; notebook_id?: string | null; by_itself?: boolean }) =>
    request<Item>('/api/meetings', json('POST', body)),
  /** The meeting's recording, which the server writes up in the note. */
  meetingRecording: (id: string, file: File, callOffset = 0) =>
    request<Item>(`/api/meetings/${id}/recording`, form({ file, call_offset: callOffset ? String(callOffset) : undefined })),
  /** Adds files to a note. None back means they're kept on the device, to be sent once Harbour can be reached. */
  attach: (id: string, files: File[]) =>
    sendOrKeep<Attached[]>(
      {
        method: 'POST',
        path: `/api/items/${id}/attachments`,
        files: { field: 'files', files },
        what: `Add ${files.map((f) => f.name).join(', ')} to a note`,
      },
      () => [],
    ),
  /** Adds a file whose address is needed straight away, to show in the text. */
  attachNow: (id: string, file: File) => request<Attached[]>(`/api/items/${id}/attachments`, form({ files: [file] })),
  /** Keeps a copy of a picture from another site with the item. */
  keepPicture: (id: string, url: string) =>
    request<{ id: string; mime: string; url: string }>(`/api/items/${id}/attachments/from-url`, json('POST', { url })),
  removeFile: (fileId: string) => request<void>(`/api/files/${fileId}`, { method: 'DELETE' }),
  /** Import a file another app exported. `app` is its name, to call the import by. */
  importArchive: (file: File, app?: string) => request<{ id: string }>('/api/import', form({ file, app: app || undefined })),
  /** Evernote's page for letting Harbour read the account. It sends the person back to /settings/evernote. */
  connectEvernote: () => request<{ url: string }>('/api/import/evernote', { method: 'POST' }),
  finishEvernote: (state: string, code: string) => request<{ id: string }>('/api/import/evernote/finish', json('POST', { state, code })),
  imports: () => request<ImportRun[]>('/api/imports'),
  undoImport: (id: string) => request<{ trashed: number; kept: number }>(`/api/imports/${id}/undo`, { method: 'POST' }),

  notebooks: () => request<Notebook[]>('/api/notebooks'),
  createNotebook: (name: string) => request<Notebook>('/api/notebooks', json('POST', { name })),
  renameNotebook: (id: string, name: string) => request<Notebook>(`/api/notebooks/${id}`, json('PATCH', { name })),
  deleteNotebook: (id: string) => request<void>(`/api/notebooks/${id}`, { method: 'DELETE' }),
  chooseNotebookDrawing: (id: string, drawing: string) => request<void>(`/api/notebooks/${id}/cover`, json('PUT', { drawing })),
  uploadNotebookPhoto: (id: string, file: File) => request<void>(`/api/notebooks/${id}/cover`, form({ photo: file })),
  removeNotebookPhoto: (id: string) => request<void>(`/api/notebooks/${id}/cover`, { method: 'DELETE' }),
  tags: () => request<Tag[]>('/api/tags'),
  deleteTag: (id: string) => request<void>(`/api/tags/${id}`, { method: 'DELETE' }),

  jobs: (status?: string) => request<Job[]>(`/api/jobs${query({ status })}`),
  retryFailed: () => request<{ retried: number }>('/api/jobs/retry-failed', { method: 'POST' }),

  /** The Google Cloud client Harbour signs in through. */
  googleSetClient: (client_id: string, client_secret: string) =>
    request<void>('/api/integrations/google/client', json('PUT', { client_id, client_secret })),
  /** Whether Gmail tells Harbour when an email arrives, and turning that on with the key its set-up command printed. */
  gmailPush: () => request<{ error: string }>('/api/google/push'),
  /** One Google sign-in for Drive, Gmail, Calendar and Contacts; `back` is the page to return to. */
  googleConnect: (back = '/settings?tab=connections') => request<{ url: string }>(`/api/integrations/google/connect${query({ back })}`),
  contactsStatus: () => request<ContactsStatus>('/api/contacts/status'),
  /** Notes and Drive files whose names start with these words, to pick after an @. */
  mentionable: (q: string, emails = false) => request<Mentionable[]>(`/api/mentions${query({ q, emails: emails || undefined })}`),
  contacts: (q = '') => request<Contact[]>(`/api/contacts${query({ q })}`),
  /** Those whose birthday is known. */
  birthdays: () => request<Contact[]>('/api/contacts/birthdays'),
  /** One person: a contact by id, or `mail:` and an address. */
  contact: (id: string) => request<Contact>(`/api/contacts/person${query({ id })}`),
  /** Say that two things don't belong together, each as a kind and an id (`task:…`), or take that back. */
  unrelated: (a: string, b: string, undo = false) => request<void>(`/api/unrelated${undo ? '/undo' : ''}`, json('POST', { a, b })),
  madeFromEmail: (thread: string) => request<MadeFromEmail>(`/api/gmail/made${query({ thread })}`),
  goesWithReceipt: (id: string) => request<{ text: string; day: string; link: string }[]>(`/api/items/${id}/receipt/with`),
  personRelated: (id: string) => request<PersonRelated>(`/api/contacts/related${query({ id })}`),
  addPerson: (p: OwnPerson) => request<Contact>('/api/contacts/own', json('POST', p)),
  changePerson: (id: string, p: OwnPerson) => request<Contact>(`/api/contacts/own/${encodeURIComponent(id)}`, json('PUT', p)),
  restorePerson: (id: string) => request<Contact>(`/api/contacts/own/${encodeURIComponent(id)}/restore`, { method: 'POST' }),
  deletePerson: (id: string) => request<void>(`/api/contacts/own/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  /** Harbour's copy of one phone's contacts. Refused unless they were `asked` for, now or before. */
  sendPhoneContacts: (device: string, book: { name: string; version: string; people: PhoneContact[]; asked: boolean }) =>
    request<{ phones: ShownPhone[] }>(`/api/contacts/phones/${device}`, json('PUT', book)),
  removePhoneContacts: (device: string) => request<void>(`/api/contacts/phones/${device}`, { method: 'DELETE' }),
  contactsSync: () => request<void>('/api/contacts/sync', { method: 'POST' }),
  googleAccounts: () => request<{ configured: boolean; accounts: GoogleAccount[] }>('/api/google/accounts'),
  /** Add another Google account; Google asks which. */
  googleAddAccount: (back = '/settings?tab=connections') => request<{ url: string }>(`/api/google/accounts/connect${query({ back })}`),
  /** Sign in again to one of the accounts already here, which Google then offers. */
  googleSignInAgain: (account = 'main', back = '/settings?tab=connections') =>
    account === 'main'
      ? api.googleConnect(back)
      : request<{ url: string }>(`/api/google/accounts/connect${query({ back, account })}`),
  googleSetService: (account: string, service: GoogleService, on: boolean) =>
    request<GoogleAccount>(`/api/google/accounts/${encodeURIComponent(account)}/services/${service}`, json('PUT', { on })),
  googleSetLabel: (account: string, label: string) =>
    request<GoogleAccount>(`/api/google/accounts/${encodeURIComponent(account)}/label`, json('PUT', { label })),
  googleRemoveAccount: (account: string) => request<void>(`/api/google/accounts/${encodeURIComponent(account)}`, { method: 'DELETE' }),
  /** Email accounts besides Google's, and whether Outlook can be added. */
  mailboxes: () =>
    request<{
      accounts: MailAccount[]
      outlook: { configured: boolean; can_set_up: boolean; own: boolean; redirect_uri: string }
      providers: MailProvider[]
    }>('/api/mailboxes'),
  /** Connects an account by its password, or says which certificate the person has to accept first. */
  imapConnect: (account: ImapAccount) =>
    request<{ account: MailAccount; certificate: null } | { account: null; certificate: string }>(
      '/api/mailboxes/imap',
      json('POST', account),
    ),
  /** Which folders Harbour needs that an account hasn't got. */
  mailboxFolders: (id: string) => request<{ missing: string[] }>(`/api/mailboxes/${encodeURIComponent(id)}/folders`),
  mailboxMakeFolders: (id: string) => request<void>(`/api/mailboxes/${encodeURIComponent(id)}/folders`, { method: 'POST' }),
  outlookSetClient: (client_id: string, client_secret: string) =>
    request<void>('/api/mailboxes/outlook/client', json('PUT', { client_id, client_secret })),
  /** Go back to the Microsoft registration that comes with Harbour. */
  outlookDropClient: () => request<void>('/api/mailboxes/outlook/client', { method: 'DELETE' }),
  outlookConnect: () => request<OutlookSignIn>('/api/mailboxes/outlook/connect', json('POST', {})),
  /** Whether the code has been typed at Microsoft yet. */
  outlookConnected: (id: string) =>
    request<{ done: boolean; account: MailAccount | null }>(`/api/mailboxes/outlook/connect/${encodeURIComponent(id)}`, { method: 'POST' }),
  mailboxOn: (id: string, on: boolean) => request<MailAccount>(`/api/mailboxes/${encodeURIComponent(id)}/on`, json('PUT', { on })),
  mailboxLabel: (id: string, label: string) =>
    request<MailAccount>(`/api/mailboxes/${encodeURIComponent(id)}/label`, json('PUT', { label })),
  mailboxRemove: (id: string) => request<void>(`/api/mailboxes/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  gmailDisconnect: () => request<void>('/api/integrations/gmail', { method: 'DELETE' }),
  gmailStatus: () => request<GmailStatus>('/api/gmail/status'),
  gmailSync: () => request<void>('/api/gmail/sync', { method: 'POST' }),
  gmailLabels: (account = 'main') =>
    request<{ labels: { id: string; name: string; left_out: boolean }[] }>(`/api/gmail/labels${query({ account })}`),
  gmailLeaveOut: (labelId: string, leftOut: boolean, account = 'main') =>
    request<{ dropped: number }>(
      `/api/gmail/labels/${encodeURIComponent(labelId)}${query({ account })}`,
      json('PUT', { left_out: leftOut }),
    ),
  gdriveDisconnect: (forget = false) => request<void>(`/api/integrations/gdrive${query({ forget })}`, { method: 'DELETE' }),
  driveStatus: () => request<DriveStatus>('/api/drive/status'),
  driveSync: () => request<void>('/api/drive/sync', { method: 'POST' }),
  /** By id; null for a file no connected account can open. */
  driveNames: (ids: string[]) =>
    request<Record<string, DriveName | null>>(`/api/drive/names?${new URLSearchParams(ids.map((id) => ['id', id]))}`),
  driveBrowse: (folder?: string) => request<DriveFolder>(`/api/drive/browse${query({ folder })}`),
  driveFile: (id: string) => request<DriveFile>(`/api/drive/files/${id}`),
  /** Files other people shared that match. */
  driveFind: (q: string, signal?: AbortSignal) => request<DriveListed[]>(`/api/drive/find${query({ q })}`, { signal }),
  /** A text file's words. */
  driveText: async (id: string) => {
    const res = await send(driveContentUrl(id), { credentials: 'include' })
    if (!res.ok) throw await failure(res)
    return res.text()
  },
  driveNewFolder: (name: string, folder: string) => request<DriveFile>('/api/drive/folders', json('POST', { name, folder })),
  driveUpload: (files: File[], folder: string) => request<DriveFile[]>('/api/drive/upload', form({ files, folder })),
  driveRename: (id: string, name: string) => request<DriveFile>(`/api/drive/files/${id}/name`, json('PUT', { name })),
  driveMove: (ids: string[], folder: string) => request<{ were: Record<string, string> }>('/api/drive/move', json('POST', { ids, folder })),
  driveCopy: (id: string) => request<DriveFile>(`/api/drive/files/${id}/copy`, { method: 'POST' }),
  driveTrashFolder: (id: string, trashed: boolean) => request<void>(`/api/drive/folders/${id}/trashed`, json('PUT', { trashed })),
  driveSharing: (id: string) => request<DriveSharing>(`/api/drive/files/${id}/sharing`),
  driveShare: (id: string, email: string, role: DriveRole) =>
    request<DriveSharing>(`/api/drive/files/${id}/sharing`, json('POST', { email, role })),
  driveShareLink: (id: string, role: DriveRole | null) =>
    request<DriveSharing>(`/api/drive/files/${id}/sharing/link`, json('PUT', { role })),
  driveShareRole: (id: string, person: string, role: DriveRole | null) =>
    request<DriveSharing>(`/api/drive/files/${id}/sharing/people/${person}`, json('PUT', { role })),
  drivePageCount: (id: string) => request<{ count: number; version: string }>(`/api/drive/files/${id}/pages`),
  driveBackup: (enabled: boolean) => request<DriveStatus['backup']>('/api/drive/backup', json('PUT', { enabled })),
  driveTranscribe: (folderId: string, enabled: boolean) =>
    request<{ affected: number }>(`/api/drive/folders/${folderId}/transcribe`, json('PUT', { enabled })),
  driveLeaveOut: (folderId: string, leftOut: boolean) =>
    request<{ dropped: number }>(`/api/drive/folders/${folderId}/left-out`, json('PUT', { left_out: leftOut })),
  driveBackupNow: () => request<void>('/api/drive/backup/run', { method: 'POST' }),
}
