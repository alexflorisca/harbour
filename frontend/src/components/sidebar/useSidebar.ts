import { useQuery } from '@tanstack/react-query'
import { createContext, useContext } from 'react'
import { useLocation } from 'react-router-dom'
import { api } from '../../api'
import { useNav, type View } from '../../lib/nav'
import { allRows, displayOf, shownLinks, sidebarEntries, useSidebarLayout } from '../../lib/sidebar'
import { useSplitNavigate } from '../../lib/split'
import { useIdle } from '../../lib/useIdle'
import type { NavLink } from '../../module'
import { notebookId, useModules } from '../../modules'
import { useFolders } from './useFolders'

interface Selection {
  view?: View
  notebook?: string | null
  tag?: string | null
  q?: string
  item?: string
}

/** What the sidebar shows and which of it is being looked at, shared by all its parts. */
export function useSidebar() {
  const nav = useNav()
  const { pathname } = useLocation()
  // Shift-click or right-click a place to open it side by side.
  const navigate = useSplitNavigate()
  const { links } = useModules()
  const layout = useSidebarLayout()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const notebooks = useQuery({ queryKey: ['notebooks'], queryFn: api.notebooks })
  const tags = useQuery({ queryKey: ['tags'], queryFn: api.tags })
  const searches = useQuery({ queryKey: ['searches'], queryFn: api.searches })
  const stats = useQuery({
    queryKey: ['stats'],
    queryFn: api.stats,
    refetchInterval: (q) => (q.state.data?.jobs_pending ? 2000 : 15000),
  })

  // Notebooks that modules keep have their own links, so they stay out of the notebook list.
  const kept = links.flatMap((link) => {
    const nb = link.notebook && notebooks.data?.find((n) => n.id === notebookId(caps.data, link.notebook))
    return nb ? [nb.id] : []
  })
  const receipts = notebooks.data?.find((nb) => nb.id === caps.data?.receipts_notebook)
  const otherNotebooks = notebooks.data?.filter((nb) => !kept.includes(nb.id) && nb !== receipts)

  const onMain = pathname === '/'
  const isView = (v: View) => onMain && nav.view === v && !nav.notebook && !nav.tag
  const inKept = !!nav.notebook && kept.includes(nav.notebook)
  const onLibrary = onMain && nav.view !== 'pinned' && nav.view !== 'trash' && !nav.tag && !inKept
  /** The notebook a module's link opens, once it exists; null for a link to a page. */
  const linkNotebook = (link: NavLink) =>
    (link.notebook ? kept.find((id) => id === notebookId(caps.data, link.notebook)) : undefined) ?? null
  const onLink = (link: NavLink) =>
    link.notebook
      ? (onMain && !!nav.notebook && nav.notebook === linkNotebook(link)) || !!link.alsoOn?.includes(pathname)
      : pathname === link.to
  const visibleLinks = shownLinks(links, layout).filter((link) => (link.notebook ? !!linkNotebook(link) : !!link.to))

  /** What's waiting behind a link: the tasks due. */
  const countOf = (link: NavLink) => (link.to === '/tasks' && stats.data?.tasks_due) || undefined

  /** Opens a list of notes, letting go of whatever the list was narrowed to before. */
  const select = (next: Selection) => nav.go({ view: 'all', notebook: null, tag: null, item: null, q: '', folder: null, ...next })

  const entries = sidebarEntries(visibleLinks, caps.data)
  const displayFor = (id: string) => {
    const entry = entries.find((e) => e.id === id)
    return entry && displayOf(entry, layout)
  }

  const folders = useFolders({ library: onLibrary })
  // Loaded ahead of opening, so the section opens at its full height instead of growing twice.
  const idle = useIdle()
  const pinned = useQuery({
    queryKey: ['items', 'sidebar-pinned'],
    queryFn: () => api.list({ pinned: true, limit: 50 }),
    enabled: folders.isOpen('pinned') || idle || layout.display.pinned === 'section',
  })

  return {
    nav,
    pathname,
    navigate,
    select,
    caps: caps.data,
    stats: stats.data,
    countOf,
    layout,
    /** All that can be arranged, shown or not. */
    rows: allRows(links, caps.data, layout),
    entries,
    displayFor,
    folders,
    pinned: pinned.data?.items,
    tags: tags.data,
    searches: searches.data,
    receipts,
    otherNotebooks,
    visibleLinks,
    linkNotebook,
    onLink,
    onMain,
    isView,
    inKept,
    onLibrary,
  }
}

export type SidebarState = ReturnType<typeof useSidebar>

export const SidebarContext = createContext<SidebarState | null>(null)

/** The sidebar's state, for a part inside it. */
export function useSidebarState(): SidebarState {
  const state = useContext(SidebarContext)
  if (!state) throw new Error('This belongs inside the sidebar')
  return state
}
