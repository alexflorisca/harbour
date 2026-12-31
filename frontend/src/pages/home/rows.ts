import type { Capabilities, SidebarLayout } from '../../api'
import { NotebookPen, type LucideIcon } from 'lucide-react'
import { arrange, linkId, shownLinks, sidebarEntries } from '../../lib/sidebar'
import type { NavLink } from '../../module'
import { notebookId } from '../../modules'

export interface Place {
  icon: LucideIcon
  label: string
  to: string
}

const ROWS = ['Daily', 'Life'] as const

/** Home's buttons, in rows with a heading each. What the sidebar tucks under More or hides stays out of here too. */
export function placeRows(all: NavLink[], caps: Capabilities | undefined, layout: SidebarLayout) {
  const links = shownLinks(all, layout)
  const shown = arrange(sidebarEntries(links, caps).map((e) => e.id), layout).main
  const places: (Place & { row: (typeof ROWS)[number]; position: number })[] = []
  if (shown.includes('library')) places.push({ icon: NotebookPen, label: 'Notes', to: '/?view=notes', row: 'Daily', position: 30 })
  for (const link of links) {
    if (link.home === false || !shown.includes(linkId(link))) continue
    const notebook = notebookId(caps, link.notebook)
    // A module's notebook link has nowhere to go until the notebook is made.
    const to = link.notebook ? notebook && `/?notebook=${notebook}` : link.to
    if (to) places.push({ icon: link.icon, label: link.label, to, ...(link.home ?? { row: 'Life', position: Infinity }) })
  }
  return ROWS.map((name) => ({
    name,
    // Not a subtraction: Infinity less Infinity is no order at all.
    places: places.filter((p) => p.row === name).sort((a, b) => (a.position === b.position ? 0 : a.position < b.position ? -1 : 1)),
  })).filter((row) => row.places.length > 0)
}
