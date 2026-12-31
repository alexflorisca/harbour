/** How the sidebar is arranged: which entries it has, their order, and where and how each one shows. */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Book, Hash, House, Library, Pin, Search, Sparkles, Sun, Trees, type LucideIcon } from 'lucide-react'
import { useEffect, useMemo } from 'react'
import { toast } from 'sonner'
import { api, type Capabilities, type SidebarLayout } from '../api'
import type { NavLink } from '../module'

export type Show = SidebarLayout['show'][string]
export type Display = SidebarLayout['display'][string]

interface SidebarEntry {
  /** "home", "library", "link:Recipes", "group:Life". */
  id: string
  label: string
  icon: LucideIcon
  /** Opens to more inside it, so it can show as a folder or as a section with a heading. */
  folder?: Display
  /** What it is, for Settings, where the label alone doesn't say. */
  hint?: string
}

// Icons for the groups links are put in, and another name gets a plain book.
const GROUP_ICONS: Record<string, LucideIcon> = { Daily: Sun, Life: Trees }
export const groupIcon = (name: string) => GROUP_ICONS[name] ?? Book

/** A link by itself, whichever group it's in. */
export const ownId = (link: NavLink) => `link:${link.label}`
/** The entry a link is in: its group, or itself. */
export const linkId = (link: NavLink) => (link.group ? `group:${link.group}` : ownId(link))

/** Every entry the sidebar can have, in its usual order. Module links sharing a group are one entry, where the
 * group's first link would be. `links` are as `placed` gives them. */
export function sidebarEntries(links: NavLink[], caps: Capabilities | undefined): SidebarEntry[] {
  const entries: SidebarEntry[] = [{ id: 'home', label: 'Home', icon: House }]
  if (caps?.ask) entries.push({ id: 'ask', label: 'Ask', icon: Sparkles })
  for (const link of links) {
    const id = linkId(link)
    if (entries.some((e) => e.id === id)) continue
    if (link.group) {
      entries.push({ id, label: link.group, icon: groupIcon(link.group), folder: 'folder' })
    } else entries.push({ id, label: link.label, icon: link.icon })
  }
  entries.push(
    { id: 'pinned', label: 'Pinned', icon: Pin, folder: 'folder' },
    { id: 'library', label: 'Library', icon: Library, folder: 'folder', hint: 'All items, Notes, Notebooks, Google Drive' },
    { id: 'searches', label: 'Saved searches', icon: Search, folder: 'section', hint: 'Search, then choose Save this search in the results' },
    { id: 'tags', label: 'Tags', icon: Hash, folder: 'section' },
  )
  return entries
}

export const EMPTY: SidebarLayout = { order: [], show: {}, display: {}, group: {} }

/** The links in the order and the groups chosen in Settings. */
export function placed(links: NavLink[], layout: SidebarLayout): NavLink[] {
  return ordered(links.map(ownId), layout).map((id) => {
    const link = links.find((l) => ownId(l) === id)!
    return { ...link, group: (layout.group[id] ?? link.group) || undefined }
  })
}

/** The same, without those hidden by themselves. The group they're in can still be hidden or under More. */
export const shownLinks = (links: NavLink[], layout: SidebarLayout) => placed(links, layout).filter((l) => layout.show[ownId(l)] !== 'hidden')

// Entries from before Daily and Life, and what they're called now.
const RENAMED: Record<string, string> = { tasks: 'link:Tasks', contacts: 'link:Contacts', 'group:Household': 'group:Life' }
const NOW_GROUPED = ['link:Tasks', 'link:Email', 'link:Calendar', 'link:Contacts', 'link:Habits', 'link:Journal']

/** A layout saved before Tasks, Email, Calendar and Contacts went into Daily, and Habits and Journal into Life (once
 * Household). Daily takes Tasks' place in the order, and what was hidden stays hidden. */
export function upgraded(layout: SidebarLayout): SidebarLayout {
  // Saved layouts have every entry in their order, and Tasks was one only before.
  if (!layout.order.includes('tasks')) return layout
  const now = (id: string) => RENAMED[id] ?? id
  return {
    ...layout,
    order: layout.order.map((id) => (id === 'tasks' ? 'group:Daily' : now(id))).filter((id) => !NOW_GROUPED.includes(id)),
    show: Object.fromEntries(
      Object.entries(layout.show)
        .map(([id, show]) => [now(id), show] as const)
        // They're all in a group now, so what was under More is tucked away already.
        .filter(([id, show]) => show === 'hidden' || !NOW_GROUPED.includes(id)),
    ),
    display: Object.fromEntries(Object.entries(layout.display).map(([id, display]) => [now(id), display])),
  }
}

/** The entries, or the links inside them, in the order chosen, which names both. Ones the order doesn't name yet, such as a module just turned on, keep their
 * usual place: straight after the entry that comes before them usually. */
export function ordered(ids: string[], layout: SidebarLayout): string[] {
  const out = layout.order.filter((id, i) => ids.includes(id) && layout.order.indexOf(id) === i)
  ids.forEach((id, i) => {
    if (out.includes(id)) return
    const before = ids
      .slice(0, i)
      .reverse()
      .find((p) => out.includes(p))
    out.splice(before ? out.indexOf(before) + 1 : 0, 0, id)
  })
  return out
}

/** The entries for the sidebar itself, under More, and hidden, each in order. */
export function arrange(ids: string[], layout: SidebarLayout) {
  const all = ordered(ids, layout)
  const where = (id: string): Show => layout.show[id] ?? 'shown'
  return {
    main: all.filter((id) => where(id) === 'shown'),
    more: all.filter((id) => where(id) === 'more'),
    hidden: all.filter((id) => where(id) === 'hidden'),
  }
}

export const displayOf = (entry: SidebarEntry, layout: SidebarLayout): Display | undefined =>
  entry.folder && (layout.display[entry.id] ?? entry.folder)

/** Every row the sidebar can have, hidden ones too, each group's links straight after it. `ids` is the order that's saved
 * when any of it changes, so what follows doesn't shift with a later version. */
export function allRows(all: NavLink[], caps: Capabilities | undefined, layout: SidebarLayout) {
  const links = placed(all, layout)
  const entries = sidebarEntries(links, caps)
  const top = ordered(
    entries.map((e) => e.id),
    layout,
  )
  const inside = (id: string) => links.filter((l) => l.group && linkId(l) === id).map(ownId)
  return { links, entries, top, inside, ids: top.flatMap((id) => [id, ...inside(id)]) }
}

/** Where a row can go: in a group (`group:Daily`), under More, or among the sidebar's entries (`shown`). */
export type Spot = `group:${string}` | 'more' | 'shown'

/** The layout with a row put in a spot, just before or after another there. Only links go in groups. */
export function put(layout: SidebarLayout, rows: ReturnType<typeof allRows>, id: string, spot: Spot, by: { before: string } | { after: string } | null): SidebarLayout {
  const order = rows.ids.filter((x) => x !== id)
  const at = !by ? -1 : 'before' in by ? order.indexOf(by.before) : order.indexOf(by.after) + 1
  order.splice(at < 0 ? order.length : at, 0, id)
  const show = { ...layout.show }
  if (spot === 'more') show[id] = 'more'
  else delete show[id]
  const link = rows.links.find((l) => ownId(l) === id)
  const group = spot.startsWith('group:') ? spot.slice('group:'.length) : ''
  const moved = link && (link.group ?? '') !== group
  return { ...layout, order, show, group: moved ? { ...layout.group, [id]: group } : layout.group }
}

const KEY = 'sidebar-layout'

function cached(): SidebarLayout {
  try {
    return upgraded({ ...EMPTY, ...JSON.parse(localStorage.getItem(KEY) ?? '{}') })
  } catch {
    return EMPTY
  }
}

/** The sidebar's layout. The last one is kept on the device too, so the sidebar doesn't shuffle while settings load. */
export function useSidebarLayout(): SidebarLayout {
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false })
  const fromServer = caps.data ? (caps.data.sidebar ?? EMPTY) : undefined
  const key = fromServer ? JSON.stringify(fromServer) : (localStorage.getItem(KEY) ?? '')
  useEffect(() => {
    if (fromServer) localStorage.setItem(KEY, JSON.stringify(fromServer))
  }, [fromServer])
  // oxlint-disable-next-line react-hooks/exhaustive-deps -- the key stands for the layout
  return useMemo(() => (fromServer ? upgraded({ ...EMPTY, ...fromServer }) : cached()), [key])
}

/** Saves a new layout, shown at once in the sidebar and kept for every device. */
export function useSaveSidebarLayout() {
  const qc = useQueryClient()
  return useMutation({
    mutationKey: ['sidebar-layout'],
    // One after another, so the last change is the one that stays.
    scope: { id: 'sidebar-layout' },
    mutationFn: api.setSidebarLayout,
    onMutate: (sidebar) => {
      void qc.cancelQueries({ queryKey: ['capabilities'] })
      qc.setQueryData<Capabilities>(['capabilities'], (c) => c && { ...c, sidebar })
    },
    onSuccess: ({ sidebar }) => {
      // With another on its way, this is behind what is shown.
      if (qc.isMutating({ mutationKey: ['sidebar-layout'] }) === 1) qc.setQueryData<Capabilities>(['capabilities'], (c) => c && { ...c, sidebar })
    },
    onError: (e) => {
      qc.invalidateQueries({ queryKey: ['capabilities'] })
      toast.error('Couldn’t change the sidebar', { description: (e as Error).message })
    },
  })
}
