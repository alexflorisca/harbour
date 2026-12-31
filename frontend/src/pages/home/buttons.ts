import { Book, FolderOpen, Library, NotebookPen, Sparkles, type LucideIcon } from 'lucide-react'
import type { Capabilities, HomeButtons, SidebarLayout } from '../../api'
import { arrange, linkId, ownId, shownLinks, sidebarEntries } from '../../lib/sidebar'
import type { NavLink } from '../../module'
import { notebookId } from '../../modules'

export interface Place {
  id: string
  icon: LucideIcon
  label: string
  to: string
}

/** Every button Home can have, and whether it's there until someone chooses. Usual ones come first, in their order. */
function offered(links: NavLink[], caps: Capabilities | undefined, layout: SidebarLayout): (Place & { usual: boolean })[] {
  // What the sidebar tucks under More or hides isn't put on Home unasked either.
  const inSidebar = shownLinks(links, layout)
  const entries = arrange(
    sidebarEntries(inSidebar, caps).map((e) => e.id),
    layout,
  ).main
  const seen = new Set(inSidebar.filter((l) => entries.includes(linkId(l))).map(ownId))
  const all: (Place & { usual: boolean; position: number })[] = [
    { id: 'notes', icon: NotebookPen, label: 'Notes', to: '/?view=notes', usual: entries.includes('library'), position: 30 },
  ]
  for (const link of links) {
    const notebook = notebookId(caps, link.notebook)
    // A module's notebook link has nowhere to go until the notebook is made.
    const to = link.notebook ? notebook && `/?notebook=${notebook}` : link.to
    const id = ownId(link)
    if (to)
      all.push({
        id,
        icon: link.icon,
        label: link.label,
        to,
        usual: link.home !== false && seen.has(id),
        position: typeof link.home === 'number' ? link.home : 1000,
      })
  }
  const extra = (id: string, icon: LucideIcon, label: string, to: string) => all.push({ id, icon, label, to, usual: false, position: 2000 })
  extra('notebooks', Book, 'Notebooks', '/notebooks')
  extra('all', Library, 'All items', '/?view=all')
  if (caps?.gdrive_connected) extra('drive', FolderOpen, 'Drive', '/?view=drive')
  if (caps?.ask) extra('ask', Sparkles, 'Ask', '/ask')
  return all.sort((a, b) => a.position - b.position)
}

/** Home's buttons in order, and the ones that could be added. */
export function homeButtons(links: NavLink[], caps: Capabilities | undefined, layout: SidebarLayout): { shown: Place[]; others: Place[] } {
  const all = offered(links, caps, layout)
  const { shown, hidden } = caps?.home_buttons ?? { shown: [], hidden: [] }
  const chosen = shown.flatMap((id) => all.find((p) => p.id === id) ?? [])
  const added = all.filter((p) => p.usual && !shown.includes(p.id) && !hidden.includes(p.id))
  const on = [...chosen, ...added]
  return { shown: on, others: all.filter((p) => !on.includes(p)) }
}

/** What to save when `ids` are the ones on Home. Ones that can't be shown now, such as a module that's off, keep their place. */
export function chosen(ids: string[], now: ReturnType<typeof homeButtons>, saved: HomeButtons | null | undefined): HomeButtons {
  const known = [...now.shown, ...now.others].map((p) => p.id)
  const shown = [...ids]
  saved?.shown.forEach((id, i) => !known.includes(id) && shown.splice(i, 0, id))
  return {
    shown,
    hidden: [...known.filter((id) => !ids.includes(id)), ...(saved?.hidden ?? []).filter((id) => !known.includes(id))],
  }
}
