/**
 * What a module can add to the app. A module is a folder in `modules/` at the top of the repository; its
 * `frontend/index.tsx` default-exports `defineModule({...})`. Module code imports the app's own code as `@/…`.
 */

import type { QueryClient, QueryKey } from '@tanstack/react-query'
import type { LucideIcon } from 'lucide-react'
import type { ComponentType, ReactElement, ReactNode } from 'react'
import type { OverKind } from './lib/over'
import type { Brief, Capabilities, ClipResult, Item, ListItem } from './api'

/** A field of GET /api/settings that holds a notebook's id. Modules add theirs by extending `Capabilities`. */
export type NotebookKey = { [K in keyof Capabilities]-?: Capabilities[K] extends string | null ? K : never }[keyof Capabilities]

export interface Page {
  path: string
  element: ReactElement
  /** What the back and forward buttons call the page. */
  name?: string
}

/** A link in the sidebar: to a page (`to`), or to a notebook the module keeps (`notebook`). */
export interface NavLink {
  icon: LucideIcon
  label: string
  to?: string
  /** The link shows once this notebook exists, and the notebook leaves the sidebar's notebook list. */
  notebook?: NotebookKey
  /** Other pages the link is lit on. */
  alsoOn?: string[]
  /** Where it sits among other modules' links, lowest first. */
  position?: number
  /** Shown inside a sidebar group of this name ("Daily", "Life"), which sits where its first link would. */
  group?: string
  /** Where its button is on Home until someone chooses their own, lowest first (Tasks is 0 and Notes 30). False to only
   * offer it there. A link that doesn't say goes last. */
  home?: number | false
  /** Also shown in the rail, the narrow sidebar beside an open item. */
  rail?: boolean
  /** Also offered in the command palette. */
  palette?: boolean
  /** The letter that opens it after G, on a keyboard. Letters are unique: shell/places.ts has the app's own. */
  key?: string
}

/** Keys written the Mac way, a space between each ("G then T", "⌘K", "J or ↓"), and what they do. */
export type Shortcut = [keys: string, what: string]

/** A kind of note the module makes, offered wherever a new note is. */
export interface NewKind {
  icon: LucideIcon
  /** In menus: "New recipe". */
  label: string
  /** In "Couldn’t create the …". */
  noun: string
  make: () => Promise<Item>
  /** New notes in this notebook are made this way. */
  notebook?: NotebookKey
}

/** Something of the module's own that's added often enough to be in every add menu, beside a note and a task. */
export interface AddLink {
  icon: LucideIcon
  /** "Journal". */
  label: string
  /** The page it's written on, at an address that starts a new one. */
  to: string
}

/** Notes with `tag` open in `View` rather than the editor, while `parse` can read their body. */
export interface ItemLayout<T = unknown> {
  tag: string
  parse: (bodyHtml: string) => T | null
  /** Whether nothing has been filled in yet: one left like that is deleted. See lib/template.ts. */
  isBlank: (bodyHtml: string) => boolean
  View: ComponentType<{ item: Item; data: T; onEdit: () => void }>
  icon: LucideIcon
  /** The button that leaves the editor: "Done editing: show the recipe". */
  doneLabel: string
}

export interface ItemAction {
  icon: ReactNode
  label: string
  onClick: () => void
}

export interface ItemTools {
  /** Runs a request that rewrites the item, with a toast while it runs and the item reloaded after. */
  layOut: (making: Promise<unknown>, loading: string, success: string) => void
}

/** How Settings offers a module that can be turned off. */
export interface ModuleSwitch {
  icon: LucideIcon
  label: string
  /** What turning it on gives you, in a sentence. */
  description: string
}

/** What a module keeps on the device, to open at once and to read with no connection. */
export interface Offline {
  /** The queries kept, by how their keys begin: `[['habits']]`. */
  keep: QueryKey[]
  /** Those of them that are many or large, by how their keys begin. They come back just after the app has opened, so they
   * don't hold it up. */
  keepLater?: QueryKey[]
  /** Fetches what someone may want while offline and hasn't opened lately. Runs now and then in the background. */
  download?: (qc: QueryClient) => Promise<unknown>
  /** Runs when the app opens with what was kept, which may be from an earlier day. `today` is yyyy-MM-dd. */
  restored?: (qc: QueryClient, today: string) => void
}

/** A sentence on Home: `text` opens `to`, and `rest` finishes it. "Risotto" + " for dinner". */
export interface HomeLine {
  text: string
  rest: string
  to: string
  /** Whether it also reads after "with", as in "A clear day, with risotto for dinner". */
  with?: boolean
}

/** Something small that is done once, or once at a time of day. */
export interface SmallThing {
  id: string
  text: string
}

/** A module's small things for today, ticked off on Home without opening the module. */
export interface SmallThings {
  /** The query they come from, on a day (yyyy-MM-dd). */
  key: (day: string) => QueryKey
  load: (day: string) => Promise<unknown>
  /** What this part of the day is for and isn't done yet. Nothing about what was missed earlier. */
  toDo: (data: unknown, now: Date) => SmallThing[]
  /** What was done on the day. */
  done: (data: unknown, day: string) => SmallThing[]
  /** Ticks one of `toDo`, or takes that back: shows it at once, and resolves when saved. */
  tick: (qc: QueryClient, id: string, day: string, done: boolean) => Promise<unknown>
  /** What they are called, and the page they're all on. */
  label: string
  to: string
}

export interface AppModule {
  /** The module's folder name. */
  name: string
  /** Set for a module that can be turned off in Settings (its backend sets `optional=True` too). Turned off, it
   * adds nothing to the app: no links, pages, new kinds, layouts or lines on Home. Notes it made stay as notes. */
  optional?: ModuleSwitch
  offline?: Offline
  pages?: Page[]
  links?: NavLink[]
  newKinds?: NewKind[]
  addLinks?: AddLink[]
  // Each layout reads its own kind of data, which only it and its View see.
  // oxlint-disable-next-line typescript/no-explicit-any
  itemLayouts?: ItemLayout<any>[]
  /** Entries for an item's menu. */
  itemActions?: (item: Item, tools: ItemTools) => ItemAction[]
  /** Shown above the item list while this notebook is open. With `photos`, what's in it is known by its picture, so it
   * opens as large photos until someone chooses a list. `title` is the page's, in place of the notebook's name. */
  listHeaders?: { notebook: NotebookKey; Header: ComponentType; title?: string; photos?: boolean }[]
  /** The module's page that the shopping list is a tab of: its title and icon, and what's under them. */
  shoppingIn?: { title: string; icon: LucideIcon; Header: ComponentType }
  /** A sentence for Home about today, or null for nothing to say. Home stays short, so only for something the day
   * turns on (tonight's dinner), never a count or a summary of the module. */
  homeLine?: (brief: Brief) => HomeLine | null
  /** Small things to tick off on Home, such as habits. */
  today?: SmallThings
  /** What the clipper says after saving a page the module took, or null for one it didn't. */
  clipLabel?: (saved: ClipResult) => string | null
  /** All of someone's email, by any of their addresses, for under their details when they're opened. With `few`, only
   * the latest few, and nothing at all when there are none: for an event with them. For several people's addresses,
   * `between` is how many of them a conversation must have. `without` are conversations already shown beside it. */
  PersonMail?: ComponentType<{ name: string; emails: string[]; few?: number; between?: number; without?: string[] }>
  /** Who is waiting for a reply, longest first, for the top of the Contacts page. `key` is the query it's kept under. */
  waiting?: { key: QueryKey; load: () => Promise<Waiting[]> }
  /** What the module shows over whatever page it's tapped on, by name: `{ event: … }`. The name is also what the page's
   * address has while one is open (lib/over.ts), so it must not be used in an address for anything else. */
  over?: Record<string, OverKind>
  /** For an address that leads to one of those, in Harbour or in another app (an email in Gmail): its name and id, as
   * `{ mail: id }`. Null for any other address. */
  opens?: (href: string) => Record<string, string> | null
  /** An invitation to an event, above the email it came in, to answer there. `calendar` is the email's calendar file and
   * `account` the Google account it's in, empty for the main one. `children` draws the email, given what to try first
   * with a link tapped in it: true when the invitation dealt with it. Draws only the email when there's nothing to answer. */
  Invitation?: ComponentType<{ id: string; calendar: string; account: string; children: (onLink: (href: string) => boolean) => ReactNode }>
  /** Adding an event to the calendar, from something open such as an email. Nothing is added until it's saved there. */
  NewEvent?: ComponentType<NewEventProps>
  /** What of the module's can be searched by itself. */
  search?: SearchPlace | SearchPlace[]
  /** Keys that work on the module's pages, for the shortcuts menu. Those that are a letter can be changed in Settings,
   * so the module asks `letterFor(e, <its name>, …)` (lib/shortcuts.ts) what was pressed. */
  shortcuts?: { title: string; keys: Shortcut[] }
  /** On every page, for work that goes on whichever is open. */
  Overlay?: ComponentType
}

/** What an event is thought to be, to check and change before it's added. */
export interface EventDraft {
  title: string
  /** ISO date. */
  day: string
  /** "HH:MM", or null for all day. */
  at: string | null
  minutes?: number | null
  /** The last day of one that goes on for days. */
  last?: string | null
  location?: string
}

export interface NewEventProps {
  /** May change while it's `reading`: the form follows until something in it is changed by hand. */
  draft: EventDraft
  /** Still finding out what the event is. */
  reading?: boolean
  /** What it's made from, which the event then links back to: an email's address or a page in Harbour. */
  source: { title: string; link: string }
  onClose: () => void
  onAdded?: () => void
}

/** Something a search found, opened by its address in Harbour (`to`) or by a link (`href`), such as an email's. */
export interface SearchHit {
  /** For something general search finds too, `<record kind>:<id>`, so it isn't listed twice. */
  id: string
  title: string
  /** A second line. */
  detail?: string
  /** At the end of the row: a date. */
  note?: string
  picture?: ReactNode
  to?: string
  href?: string
  /** A note, file or email, shown and opened as search does any other. */
  item?: ListItem
}

export interface SearchAsk {
  qc: QueryClient
  caps: Capabilities | undefined
  /** The address of the page the search was opened from, when that page is this place's own. */
  here: URL | null
  limit: number
  signal: AbortSignal
}

/** One kind of thing that can be searched by itself: plants, email, tasks. Search opened from its page lists it first,
 * and it has a pill in every search. */
export interface SearchPlace {
  /** "plants". Unique among places. */
  id: string
  /** On its pill and over its results: "Plants". The box then says "Search Plants". */
  label: string
  icon: LucideIcon
  /** Whether a page is about this. */
  on: (page: URL, caps: Capabilities | undefined) => boolean
  /** Holds notes, so it understands `tag:`, `is:pinned` and the rest. */
  notes?: boolean
  /** Offered only from its own page, and what's searched for there isn't remembered. */
  private?: boolean
  /** The best matches first. With nothing typed yet, a few things worth offering, or none. */
  find: (q: string, ask: SearchAsk) => Promise<SearchHit[]>
  /** Where the rest of the results are, if the page can show them. */
  more?: (q: string) => { label: string; to: string } | null
  /** What can be done when nothing is found: add it. */
  missing?: (q: string) => { label: string; to: string; state?: unknown } | null
}

/** Someone waiting for a reply. */
export interface Waiting {
  address: string
  name: string
  /** What they're waiting for an answer to, opened in Harbour. */
  link: string
}

export function defineModule(module: AppModule): AppModule {
  return module
}
