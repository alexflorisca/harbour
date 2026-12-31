import { NotebookPen, type LucideIcon } from 'lucide-react'
import type { Capabilities, SidebarLayout } from '../../api'
import { arrange, linkId, shownLinks, sidebarEntries } from '../../lib/sidebar'
import type { NavLink } from '../../module'
import { notebookId } from '../../modules'

export interface Place {
  icon: LucideIcon
  label: string
  to: string
}

/** Home's buttons, in order. What the sidebar tucks under More or hides stays out of here too. */
export function homeButtons(all: NavLink[], caps: Capabilities | undefined, layout: SidebarLayout): Place[] {
  const links = shownLinks(all, layout)
  const shown = arrange(sidebarEntries(links, caps).map((e) => e.id), layout).main
  const places: (Place & { position: number })[] = []
  if (shown.includes('library')) places.push({ icon: NotebookPen, label: 'Notes', to: '/?view=notes', position: 30 })
  for (const link of links) {
    if (link.home === false || !shown.includes(linkId(link))) continue
    const notebook = notebookId(caps, link.notebook)
    // A module's notebook link has nowhere to go until the notebook is made.
    const to = link.notebook ? notebook && `/?notebook=${notebook}` : link.to
    if (to) places.push({ icon: link.icon, label: link.label, to, position: link.home ?? 1000 })
  }
  return places.sort((a, b) => a.position - b.position)
}
