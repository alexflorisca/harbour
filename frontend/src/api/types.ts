/** What the server sends and takes. */

export type Kind = 'note' | 'document' | 'audio'

export interface FileRef {
  id: string
  filename: string
  mime: string
  size: number
  role: 'original' | 'searchable'
  url: string
  /** Whether its text has been read yet. */
  processed?: boolean
  /** A recording's own transcript. */
  text?: string
}

export interface ListItem {
  id: string
  kind: Kind
  title: string
  /** An emoji shown before the title, '' for none. */
  icon: string
  summary: string
  status: 'ready' | 'processing' | 'failed'
  pinned: boolean
  notebook_id: string | null
  notebook_name: string | null
  source: string
  created_at: string
  updated_at: string
  preview: string
  snippet: string | null
  /** How a search result matched: by its words, by meaning, or both. Null outside search. */
  match: 'keyword' | 'meaning' | 'both' | null
  tags: string[]
  file: { id: string; mime: string; url: string } | null
  drive: { id: string; mime: string; can_edit: boolean } | null
  /** Set for an indexed Gmail message: opening it goes to Gmail. */
  email: EmailRef | null
  /** Set for a receipt that is laid out as one. Missing from a copy kept on the device by an older version. */
  receipt?: ReceiptSlip | null
}

/** What a list shows of a receipt. Dates are ISO, and anything not known is ''. */
export interface ReceiptSlip {
  shop: string
  day: string
  total: string
  return_by: string
  warranty_until: string
  /** The first few things bought, and how many there are after them. */
  lines: { what: string; price: string }[]
  more: number
}

export interface EmailRef {
  link: string
  from: string
  message_id?: string
  attachments?: EmailAttachment[]
  /** How much of the item's text is the email itself; the rest is read from its attachments. */
  body_chars?: number | null
  /** The email itself, tidied for reading. Missing from a copy kept on the device by an older version. */
  body?: string
}

export interface EmailAttachment {
  part_id: string
  filename: string
  mime: string
  size: number
  status: 'pending' | 'done' | 'skipped' | 'failed'
  reason: string | null
}

export interface ListResult {
  items: ListItem[]
  hit_markers: [string, string]
  /** The query with misspellings corrected, when any were. */
  corrected: string | null
  /** The query with the corrected words quoted, to search for exactly what was typed. */
  uncorrected?: string | null
  /** Dates said in words that became filters, each with the query minus those words. */
  understood?: { label: string; without: string }[]
  /** Meaning search was still loading, so these are keyword matches only; asking again soon adds the rest. */
  meaning_pending?: boolean
}

export interface DriveInfo {
  id: string
  name: string
  mime: string
  size: number | null
  modified_time: string | null
  web_link: string | null
  text_state: 'none' | 'pending' | 'done' | 'failed' | 'imported'
  native: boolean
  path: { id: string; name: string }[]
  /** Whether Harbour may change files in its Google account's Drive. */
  can_edit: boolean
}

/** What may be done to a file or folder in Drive, by the person and by Harbour. */
export type DriveCan = Record<'edit' | 'rename' | 'move' | 'trash' | 'share' | 'copy' | 'add', boolean>

/** A file or folder looked up in Drive itself, other people's included. */
export interface DriveFile extends Omit<DriveInfo, 'path' | 'can_edit'> {
  is_folder: boolean
  /** Its page in Harbour, for one that is indexed. */
  item_id: string | null
  /** Whose it is, when it isn't the person's own. */
  owner: string | null
  shared: boolean
  trashed: boolean
  can: DriveCan
  /** Harbour may only read this account's Drive until the person reconnects it. */
  reconnect: boolean
  /** The Google account it's in, "main" for the one you sign in with. */
  account?: string
}

/** A file in a list that isn't indexed, because it is someone else's. */
export interface DriveListed {
  id: string
  name: string
  mime: string
  size: number | null
  modified_time: string | null
  owner: string | null
}

export type DriveRole = 'reader' | 'commenter' | 'writer'

export interface DriveSharing {
  /** What anyone with the link may do; null when the link alone opens nothing. */
  link: DriveRole | null
  web_link: string | null
  people: { id: string; role: DriveRole | 'owner' | 'organizer' | 'fileOrganizer'; name: string; email: string }[]
}

export interface Item {
  id: string
  kind: Kind
  title: string
  /** An emoji shown before the title, '' for none. */
  icon: string
  title_is_auto: boolean
  body_html: string
  /** Changes whenever the body does; sent back with a save so an edit of an older copy is refused. */
  body_version: string
  body_text: string
  /** The text note lists show under the title. */
  preview?: string
  receipt?: ReceiptSlip | null
  extracted_text: string
  extracted_markdown: string
  summary: string
  notebook_id: string | null
  notebook_name: string | null
  source: string
  status: 'ready' | 'processing' | 'failed'
  error: string | null
  pinned: boolean
  organised: boolean
  created_at: string
  updated_at: string
  trashed_at: string | null
  tags: string[]
  /** Given by Harbour itself, leaving out any that are also the person's own. Missing on a note saved on the device before. */
  auto_tags?: string[]
  files: FileRef[]
  drive: DriveInfo | null
  email: EmailRef | null
  reminders: Reminder[]
  backlinks: { id: string; title: string; kind: Kind; source: string }[]
}

export interface OfflineNotes {
  /** Every note worth keeping on the device, those already there included. */
  ids: string[]
  notes: { version: string; item: Item }[]
  /** Whether there are more to ask for. */
  more: boolean
}

/** How the user ordered today's tasks and reminders: `t:<id>` and `r:<id>`, most important first. */
export interface TodayOrder {
  day: string | null
  keys: string[]
}

export interface Reminder {
  id: string
  item_id: string
  due: string
  text: string
  done: boolean
  source: 'auto' | 'manual' | 'receipt' | 'email'
  created_at: string
  item_title: string
  item_kind: Kind
  item_source: string | null
  calendar_link?: string | null
  /** A booking (appointment, flight, stay, table, tickets): shown as an event, not ticked off. */
  event: boolean
  /** A booking's time, "HH:MM", when its email gave one. */
  time: string | null
}

export interface CalendarEvent {
  id: string
  /** When it last changed in Google. Bookings from emails don't have one. */
  updated?: string | null
  title: string
  all_day: boolean
  start: string
  end: string
  location: string | null
  link: string | null
  /** Set on a booking from an email that the calendar doesn't have: the item it came from. */
  item_id?: string
  /** And the reminder it's kept as. */
  reminder_id?: string
  /** Whether it's a meeting: other people are invited, or there's a call to join. */
  meeting?: boolean
  /** The other people invited, by name. */
  attendees?: string[]
  /** The address of the call, when it has one. */
  call_url?: string | null
  /** The Google account whose calendar it is in: empty for the main one. */
  account_id?: string
  /** Whether it can be changed for everyone, rather than only by whoever set it up. */
  editable?: boolean
  repeats?: boolean
  /** How many others are invited. */
  guests?: number
}

/** One of today's meetings, and whether it has been recorded, or is to be when it starts. */
export interface Meeting extends CalendarEvent {
  recorded: boolean
  planned?: boolean
}

/** Something for the phone to alert about, as backend/app/alerts.py describes. */
export interface Alert {
  /** The same each time it's asked for; shown once. */
  key: string
  title: string
  /** `{time}` in it stands for the time of `starts` here. */
  text: string
  /** Without a time zone, that time wherever the phone is. */
  at: string
  url: string
  kind: string
  starts: string | null
  meeting: string | null
  task: string | null
  due: string | null
}

export interface Task {
  id: string
  text: string
  due: string | null
  /** "HH:MM" on that day, when the phone alerts; null for any time. */
  time: string | null
  /** "wd" for weekdays, else a count and d, w, m or y: "2w" is fortnightly. */
  repeat: string | null
  list: string | null
  done: boolean
  done_at: string | null
  item_id: string | null
  item_title: string | null
  item_source?: string | null
  /** What it was made from when that isn't an item, such as an email: its address, and what it's called. */
  link?: string | null
  link_title?: string | null
  /** 1 is highest, 3 lowest, 0 none. */
  priority: number
  parent_id: string | null
  /** Who shared the list it's on, when it is someone else's. */
  shared_by?: string | null
  /** The day it was first for, once Home has moved it on along with others. */
  put_off?: string | null
  /** It was on the shopping list before it was added again. */
  already?: boolean
  /** Where it is in a shop, for something on the shopping list: its aisle, that one's place, and what it is without the amount. */
  aisle?: { at: number; name: string; thing: string }
  /** An amount was added to the line for it on the shopping list. */
  added_to?: boolean
  /** In the brief: about how long it takes, and whether it's a phone call. */
  minutes?: number
  call?: boolean
  /** The people, notes and files its words name. */
  mentions?: Mention[]
  /** Set aside until someone replies, or until that day (YYYY-MM-DD). Null once it's back. */
  waiting?: (TaskEmail & { until: string }) | null
  /** What it asks because of an email: whether it's done, that they replied, that nobody has, or whether to wait. */
  asks?: (TaskEmail & { kind: 'looks_done' | 'replied' | 'no_reply' | 'wait' }) | null
  created_at: string
  updated_at: string
}

/** What helps get a task done: only what clearly goes with it, so any of these can be empty. */
export interface TaskNeeds {
  people: { id: string; name: string; phones: string[] }[]
  /** Those with a number to ring. `email` is where it was read, when it isn't from the address book. */
  organisations: { name: string; phone: string; email: NeededEmail | null }[]
  emails: NeededEmail[]
  /** Documents that came with an email. `link` opens the email. */
  files: NeededEmail[]
  notes: ListItem[]
}

export interface NeededEmail {
  title: string
  from: string
  at: string
  link: string
}

/** Who a task is waiting on or heard from ('' when not known), and the email it's about. */
export interface TaskEmail {
  who: string
  link: string | null
  subject: string
}

/** Where in a text someone or something is named, and the address that opens them. */
export interface Mention {
  start: number
  end: number
  to: string
}

/** A note, file, email or something a module keeps, to name after an @. */
export interface Mentionable {
  name: string
  to: string
  icon: string
  kind: Kind
  source: string
  /** What it is, for something of a module's: "Plant". */
  label?: string
}

export type EntityKind = 'person' | 'org' | 'place' | 'thing'

/** A person, organisation, place or thing Harbour found in more than one item. */
export interface Entity {
  id: string
  name: string
  kind: EntityKind
  count: number
  /** What tells this one apart from another with the same name, such as "British Gas" for one of two Daves. */
  label?: string | null
}

export interface EntityPage {
  id: string
  name: string
  kind: EntityKind
  hidden: boolean
  label: string | null
  items: ListItem[]
  /** Emails, files and notes that name it without being read for it. */
  mentions: ListItem[]
  tasks: Task[]
  dates: { id: string; item_id: string; due: string; text: string }[]
  together: Entity[]
  /** Their card from the address book, when one matches. */
  contact: PersonContact | null
  /** Mail to or from their addresses. */
  emails: ListItem[]
}

export interface PersonContact {
  name: string
  org: string | null
  title: string | null
  emails: string[]
  /** Comma-separated. */
  phones: string | null
  photo: string | null
  sent: number
  received: number
  last_at: string | null
  source: 'google' | 'email' | 'own'
}

export interface Contact {
  id: string
  /** Their address when no name is known. */
  name: string
  /** First and last name; empty when it can't be told which is which. */
  given: string
  family: string
  org?: string | null
  title?: string | null
  /** Comma-separated. */
  phones?: string | null
  photo?: string | null
  emails: string[]
  sent: number
  received: number
  last_at: string | null
  /** "1990-03-14", or "03-14" without the year; empty when not known. */
  birthday?: string
  /** Added in Harbour, and saved in Google Contacts too. */
  in_google?: boolean
  /** The person's page, when notes mention them. */
  page_id: string | null
}

/** What goes with someone, a few of each. */
export interface PersonRelated {
  /** The next events with them. */
  events: Pick<CalendarEvent, 'id' | 'account_id' | 'title' | 'start' | 'all_day'>[]
  /** Open tasks that name them, or came from an email with them. */
  tasks: Task[]
  notes: ListItem[]
  /** Whether there are more notes about them than these. */
  more_notes: boolean
}

/** What was already made from an email. */
export interface MadeFromEmail {
  tasks: Task[]
  events: PersonRelated['events']
  receipts: ListItem[]
}

/** What can be set about someone added in Harbour. */
export interface OwnPerson {
  name: string
  org: string
  phones: string[]
  emails: string[]
}

export interface ContactsStatus {
  google: boolean
  can_connect: boolean
  /** People added in Harbour are saved to Google Contacts, in this account. */
  saves: boolean
  account: string
  /** How many people added in Harbour aren't in Google Contacts. */
  only_here: number
  saved: number
  synced_at: string | null
  error: string | null
  /** The phones whose own contacts are shown. */
  phones: ShownPhone[]
}

export interface ShownPhone {
  device: string
  name: string
  /** The app's mark for the contacts it last sent. */
  version: string
  at: string
  count: number
}

/** Someone in a phone's contacts, as the Android app reads them. */
export interface PhoneContact {
  id: string
  name: string
  given?: string
  family?: string
  nickname?: string
  org?: string
  title?: string
  phones: string[]
  emails: string[]
}

export interface Connections {
  mentioned_in: ListItem[]
}

export interface TaskList {
  name: string
  open: number
  /** The people one of your own lists is shared with, by name. */
  shared_with?: string[]
  /** Who shared it with you. */
  shared_by?: string | null
  /** The one shopping list, which is there even with nothing on it. */
  shopping?: boolean
}

/** Someone a task list can be shared with. */
export interface ListPerson {
  email: string
  name: string
  picture: string | null
  /** False for someone invited who hasn't signed in yet. */
  joined: boolean
  shared: boolean
}

export interface Revision {
  id: number
  title: string
  created_at: string
  preview: string
}

export interface Notebook {
  id: string
  name: string
  count: number
  created_at?: string
  /** When a note in it last changed; null while it is empty. */
  updated_at?: string | null
  /** What is drawn on its front while it has no photo: names from pages/notebooks/drawings.tsx. */
  drawing?: string[]
  /** The address of its photo, or null for none. */
  cover?: string | null
  cover_credit?: string
  /** Its drawing is still being chosen. */
  cover_pending?: boolean
}

export interface Tag {
  id: string
  name: string
  count: number
}

export interface Stats {
  all: number
  drive: number
  gmail: number
  notes: number
  pinned: number
  trashed: number
  jobs_pending: number
  jobs_failed: number
  tasks_due: number
}

/** What a task was made from: an item, or something else by its address, such as an email. */
export interface MadeFrom {
  item_id?: string | null
  link?: string | null
  link_title?: string | null
}

/** A meeting's action item, as a task to check. `key` is how the note says it; `keep` is false for someone else's. */
export type ActionItem = Extract<VoiceAction, { type: 'task' }> & { key: string; keep: boolean }

/** Something a spoken command asked for, for the person to check before it is saved. */
export type VoiceAction = {
  /** Who its words were taken to mean, to change if that's wrong. */
  people?: MeantPerson[]
} & (
  | ({
      type: 'task'
      text: string
      due: string | null
      time?: string | null
      repeat: string | null
      list: string | null
      priority: number
    } & MadeFrom)
  /** A note to start, or with `into`, words to add to one there is. `options` are others it could be. */
  | { type: 'note'; text: string; into?: NoteRef | null; options?: NoteRef[]; detail?: string; title?: string }
  /** For a module to do, such as a journal entry. It carries whatever else that module needs to save it. */
  | {
      type: 'module'
      kind: string
      label: string
      text: string
      detail?: string
      /** For an event, when there are several calendars it could go to: which one, and them all. */
      account?: string
      calendars?: CalendarChoice[]
    }
)

export interface NoteRef {
  id: string
  title: string
}

/** Someone called by first name: `said` is how, `name` is what the action's words have now. */
export interface MeantPerson {
  said: string
  name: string
  options: string[]
}

/** What there is to do on a page just added: all of it (a to-do list), some of it, or nothing. */
export interface PageTasks {
  kind: 'list' | 'some' | 'none'
  actions: VoiceAction[]
}

/** Something spoken words can be kept as: a task, a note, or a module's kind such as a journal entry. */
export interface SpokenKind {
  kind: string
  label: string
}

/** What was heard and the actions in it. `kinds` comes once the speaker has finished. */
export interface Heard {
  text: string
  actions: VoiceAction[]
  kinds?: SpokenKind[]
  /** The notes changed last, to add to. */
  notes?: NoteRef[]
  /** It was a question, for Ask. */
  question?: boolean
}

/** What something typed in plain words asks for. */
export interface TypedPlan extends Heard {
  /** Why no AI read it, when none did. */
  by_rules?: string
}

export interface ClaudeCode {
  enabled: boolean
  installed: boolean | null
  signed_in: boolean | null
  plan: string | null
  error: string | null
}

export interface AiProvider {
  id: string
  name: string
  note: string
  keys_url: string
  needs_key: boolean
  takes_key: boolean
  has_key: boolean
  /** Set in Settings (so it can be removed there), not from the server's environment. */
  key_saved: boolean
  /** The end of the key, to tell which one it is. The key itself is never sent. */
  key_hint: string | null
  key_env: string | null
  model: string
  default_model: string
  custom_url: boolean
  base_url: string | null
  configured: boolean | null
}

export type Units = 'metric' | 'imperial'

/** The sidebar's entries in order, and where and how each shows. Entries not named keep their usual place and look. */
export interface SidebarLayout {
  order: string[]
  show: Record<string, 'shown' | 'more' | 'hidden'>
  display: Record<string, 'folder' | 'section'>
  /** The group a link was moved to, by the link's id: "Daily", or empty for none. */
  group: Record<string, string>
}

/** Home's buttons, by id: those on it in order, and those taken off. One in neither is where it usually is. */
export interface HomeButtons {
  shown: string[]
  hidden: string[]
}

export interface AiSettings {
  provider: string
  available: boolean
  providers: AiProvider[]
}

export interface BackupProblem {
  where: 'drive' | 'computer'
  /** When one last finished, if ever. */
  last: string | null
  text: string
}

export interface CalendarChoice {
  id: string
  name: string
}

/** Whether Claude's own apps can reach this Harbour, at which address, and the ones that are connected. */
export interface ClaudeApp {
  on: boolean
  address: string
  links: { id: string; created_at: string; last_used: string }[]
}

/** A key one of the person's own small apps uses, such as Raycast. The key itself is shown only when it is made. */
export interface AppKey {
  id: string
  name: string
  created_at: string
  last_used: string | null
}

/** What Claude asked for when it sent someone to the page that lets it in, and their answer. */
export interface ClaudeAsked {
  allow: boolean
  response_type: string
  client_id: string
  redirect_uri: string
  code_challenge: string
  code_challenge_method: string
  state: string
  resource: string
}

export interface Capabilities {
  storage: string
  ai: boolean
  /** Who answers questions on the Ask page, if anyone. */
  ask: 'claude' | 'local' | null
  ai_model: string
  /** Which AI is chosen (claude, claude_code, openai, gemini...), and its everyday name ("ChatGPT"). */
  ai_provider?: string
  ai_name?: string
  /** Claude through Claude Code on the server's computer, signed in with a Claude subscription. */
  claude_code?: ClaudeCode
  semantic: boolean
  mail: { user: string; folder: string; checked_at: string | null; error: string | null } | null
  ocr: boolean
  transcription: boolean
  whisper_model: string
  layout: boolean
  auto_titles: 'local' | 'heuristic' | 'off'
  voice_commands: 'local' | 'rules' | 'off'
  /** Who reads a photo of a handwritten list into tasks, if anyone. */
  scan_tasks: 'claude' | 'ocr' | null
  gdrive_configured: boolean
  google_client_saved?: boolean
  /** Whether the main Google account is connected, whatever is ticked. */
  google_linked?: boolean
  gdrive_connected: boolean
  gmail_connected: boolean
  calendar_connected: boolean
  /** The Google accounts whose calendars a new event can go to, by the ids events have (`account_id`). */
  calendars?: CalendarChoice[]
  /** The one it goes to unless another is chosen: the last chosen, or the main one. */
  calendar_writer?: string | null
  contacts_connected: boolean
  /** Backups that are on but aren't working, and why. */
  backup_problems?: BackupProblem[]
  receipts_notebook: string | null
  /** Modules turned off in Settings, by name. */
  modules_off: string[]
  /** How the sidebar is arranged, or null for the usual sidebar. */
  sidebar?: SidebarLayout | null
  /** The buttons chosen for Home, or null for the usual ones. */
  home_buttons?: HomeButtons | null
  /** Keyboard shortcuts that were changed, by id (lib/shortcuts.ts), or null when none are. */
  shortcuts?: Record<string, string[]> | null
  /** What amounts are shown in. */
  units?: Units
  auth_required: boolean
  /** Who is signed in, when the server has accounts. */
  account: Account | null
  /** False until the welcome has been seen or skipped, the first time a library is opened. */
  welcomed?: boolean
  mcp_url: string
  backend_dir: string
}

export interface Account {
  id: string
  email: string
  name: string
  picture: string | null
  /** Runs this Harbour and invites the others. */
  owner: boolean
}

export interface People {
  users: { id: string; email: string; name: string; picture: string | null; created_at: string; last_seen: string | null }[]
  invites: { email: string; invited_at: string }[]
}

export interface Job {
  id: number
  type: string
  item_id: string | null
  title: string | null
  status: string
  error: string | null
  attempts: number
  created_at: string
  updated_at: string
}

export interface ListParams {
  q?: string
  /** One kind, or several comma-separated: 'note,document'. */
  kind?: string
  notebook_id?: string
  tag?: string
  trashed?: boolean
  pinned?: boolean
  source?: string
  limit?: number
  offset?: number
  sort?: 'updated' | 'created' | 'oldest' | 'title'
}

/** Modules add what they contribute to the brief by extending this interface. */
export interface Brief {
  date: string
  tasks: Task[]
  open_tasks: number
  reminders: Reminder[]
}

/** A saved web page. Modules that save some pages their own way add a field saying so. */
export interface ClipResult extends Item {
  existing: boolean
}

export type GoogleService = 'gmail' | 'drive' | 'calendar'

/** A connected Google account: the main one you sign in with, or another added for its mail, files and calendar. */
export interface GoogleAccount {
  /** "main" for the account you sign in with. */
  id: string
  main: boolean
  email: string
  /** Your own name for it, such as "Work" or "Personal". Empty until given. */
  label: string
  name: string
  picture: string | null
  error: string | null
  /** Whether each is ticked (`on`) and whether Google allowed it (`granted`). Harbour uses it only when both hold. */
  services: Record<GoogleService, { on: boolean; granted: boolean }>
}

/** A connected mailbox that isn't Google's. */
export interface MailAccount {
  id: string
  /** "outlook", or "imap" for one connected with a password. */
  kind: string
  email: string
  /** Whose account it is; for "imap", what its provider is called. */
  name: string
  label: string
  /** Whether Harbour reads it. */
  on: boolean
  error: string | null
  can_act: boolean
}

/** An email provider Harbour knows the servers of. */
export interface MailProvider {
  id: string
  name: string
  domains: string[]
  /** What to do there first, and where that's explained. */
  how: string
  link: string
  imap: [host: string, port: number]
  smtp: [host: string, port: number]
  /** The servers for addresses on a domain of the person's own, where they are others. */
  own: [imap: string, smtp: string] | null
}

/** An email account to connect with a password. */
export interface ImapAccount {
  email: string
  password: string
  provider?: string
  imap?: { host: string; port: number }
  smtp?: { host: string; port: number }
  user?: string
  /** The certificate the person said to trust. */
  certificate?: string
}

/** Signing in to Microsoft: a code to type at the address, or, without one, an address to go to. */
export interface OutlookSignIn {
  id?: string
  code?: string
  url: string
}

export interface GmailStatus {
  /** "main", or another account's id. */
  account?: string
  /** Whose mailbox it is: "Gmail", "Outlook". */
  provider?: string
  can_act?: boolean
  /** Each account whose mail Harbour reads (only on the combined answer). */
  accounts?: GmailStatus[]
  granted: boolean
  enabled: boolean
  address: string | null
  messages: number
  scanned: number
  /** Every message in the account, from Gmail: an upper bound for how far the first read has got. */
  total?: number | null
  syncing: boolean
  last_sync: string | null
  indexed: boolean
  error: { text: string; link: string | null; reconnect: boolean } | null
  attachments?: { read: number; waiting: number }
}

export interface DriveStatus {
  configured: boolean
  connected: boolean
  error: string | null
  /** Each account whose Drive Harbour reads. */
  accounts?: (DriveStatus['index'] & { account: string; email: string })[]
  index: {
    files: number
    folders: number
    text_done: number
    text_pending: number
    text_failed: number
    name_only: number
    media_pending: number
    media_done: number
    transcribe_folders: number
    syncing: boolean
    scanned: number
    last_sync: string | null
    indexed: boolean
    /** Why the last sync failed, in words to show, with what to do about it. */
    error: { text: string; link: string | null; reconnect: boolean } | null
  }
  backup: {
    enabled: boolean
    allowed: boolean
    files_total: number
    files_backed_up: number
    last_backup: string | null
    last_snapshot: string | null
    running: boolean
    error: string | null
  }
}

export interface DriveName {
  name: string
  mime: string
}

export interface DriveFolder {
  folder: { id: string; name: string }
  transcribe: { setting: 'on' | 'inherited' | null; media: number; available: boolean }
  left_out: 'on' | 'inherited' | null
  path: { id: string; name: string }[]
  /** `count` is null for a folder that isn't indexed. */
  folders: { id: string; name: string; count: number | null }[]
  items: ListItem[]
  /** Files that aren't indexed, in folders other people shared. */
  files: DriveListed[]
  can: DriveCan
  reconnect: boolean
  /** The Google account it's in, "main" for the one you sign in with. */
  account?: string
}

export interface AskSource {
  n: number
  id: string
  title: string
  /** An item's kind, or for a record (source "record") what it is: "event", "task", "transaction"… */
  kind: Kind | string
  source: string
  notebook: string | null
  created_at: string
  /** Where a record opens (a page in the app, or a web address), or an email in Gmail. Null for other items. */
  link?: string | null
  /** Who sent an email. */
  from?: string | null
}

/** Someone an answer names. */
export interface AskPerson extends Contact {
  /** Their name as the answer has it. */
  said: string | null
  /** The answer gives their address or phone number, or cites their contact. */
  reach: boolean
  /** The source that is their contact. */
  n?: number
}

/** A calendar event, task, contact or module record that matched a search. */
export interface FoundRecord {
  kind: string
  id: string
  title: string
  date: string | null
  link: string | null
  score: number
}

export type AskEvent =
  | { type: 'status'; data: { step: 'planning' | 'adding' } }
  /** It asked for something to be added, not answered. */
  | { type: 'actions'; data: { actions: VoiceAction[]; kinds: SpokenKind[]; notes: NoteRef[] } }
  | { type: 'plan'; data: string[] }
  | { type: 'sources'; data: AskSource[] }
  /** Matches the AI isn't shown, as they look like they hold a password or an identity document. */
  | { type: 'kept'; data: AskSource[] }
  | { type: 'text'; data: string }
  | { type: 'done'; data: { cited: number[]; people: AskPerson[] } }
  | { type: 'error'; data: { message: string } }

/** A receipt as edited in place: dates as ISO dates, or '' when not known. */
export interface ReceiptIn {
  shop: string
  date: string
  total: string
  lines: { what: string; price: string }[]
  order: string
  paid_with: string
  return_by: string
  warranty_until: string
  notes: string[]
}

export interface DuplicateGroup {
  match: 'same' | 'similar'
  items: ListItem[]
}

export type BulkAction = 'trash' | 'restore' | 'delete' | 'pin' | 'unpin' | 'move' | 'tag' | 'untag'

export interface SavedSearch {
  id: string
  name: string
  query: string
}

/** Notes brought in from another app: how far it has got, or how it went. */
export interface ImportRun {
  id: string
  name: string
  state: 'running' | 'done' | 'failed' | 'undone'
  created_at: string
  finished_at: string | null
  /** How many notes and files are in it, once it has been read. */
  total: number | null
  created: number
  skipped: number
  /** What can't come across, by what it is. */
  left_out: Record<string, number>
  notebooks: string[]
  /** What else came back, from an export of Harbour's own: { Tasks: 12 }. */
  also: Record<string, number>
  /** Reminders and the like that come back once Google has brought the email or file they are on. */
  waiting: number
  error: string | null
}

export interface JobsSummary {
  running: { id: number; type: string; item_id: string | null; title: string | null }[]
  queued: Record<string, number>
  failed: { id: number; type: string; item_id: string | null; title: string | null; error: string | null }[]
  failed_total: number
}

/** Tags Harbour gives notes itself, from one list. */
export interface AutoTags {
  on: boolean
  /** Whether there is an AI to read the notes. */
  available: boolean
  tags: { id: string; name: string; scope: string; count: number }[]
  /** Notes still to be read. */
  waiting: number
}

export interface Suggestions {
  notebook: { id: string; name: string; score: number; sure: boolean } | null
}
