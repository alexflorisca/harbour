import clsx from 'clsx'
import {
  ChevronRight,
  Ellipsis,
  Hash,
  House,
  Library,
  Pin,
  Search,
  SlidersHorizontal,
  Sparkles,
  type LucideIcon,
} from 'lucide-react'
import type { ReactNode } from 'react'
import { arrange, groupIcon, linkId, ownId, type Spot } from '../../lib/sidebar'
import Collapse from '../Collapse'
import { LibraryItems, ModuleLink, PinnedItems, SavedSearches, TagChips } from './contents'
import { Folder, NavItem, Section, TagChip } from './parts'
import { useSidebarState, type SidebarState } from './useSidebar'

/** One entry of the sidebar: a row (or folder) among the others, or a section with a heading of its own. */
type Shown = { row: ReactNode } | { section: ReactNode }

/** The entries as arranged in Settings. Rows run together; a section stands on its own, with space around it. */
export function Entries() {
  const state = useSidebarState()
  const arranged = arrange(
    state.entries.map((e) => e.id),
    state.layout,
  )

  const blocks: ({ rows: ReactNode[] } | { section: ReactNode })[] = []
  for (const id of arranged.main) {
    const shown = entry(id, state, state.displayFor(id) === 'section', 'shown')
    if (!shown) continue
    const last = blocks.at(-1)
    if ('section' in shown) blocks.push(shown)
    else if (last && 'rows' in last) last.rows.push(shown.row)
    else blocks.push({ rows: [shown.row] })
  }

  // Under More everything is a folder, so More stays a short list.
  const more = arranged.more.flatMap((id) => {
    const shown = entry(id, state, false, 'more')
    return shown && 'row' in shown ? [shown.row] : []
  })
  if (more.length) {
    // More sits after the last run of rows, before any sections that follow it.
    const last = blocks.findLast((b) => 'rows' in b)
    const folder = <More key="more">{more}</More>
    if (last) last.rows.push(folder)
    else blocks.unshift({ rows: [folder] })
  }

  return blocks.map((block, i) =>
    'rows' in block ? (
      <div key={i} className="space-y-px">
        {block.rows}
      </div>
    ) : (
      block.section
    ),
  )
}

const PAGES: Record<string, { icon: LucideIcon; label: string }> = {
  home: { icon: House, label: 'Home' },
  ask: { icon: Sparkles, label: 'Ask' },
}

/** A row that can be dragged to another spot: see EntriesNav. */
function Movable({ id, spot, children }: { id: string; spot: Spot; children: ReactNode }) {
  return (
    <div data-row={id} data-spot={spot}>
      {children}
    </div>
  )
}

function entry(id: string, state: SidebarState, asSection: boolean, spot: Spot): Shown | null {
  const shown = contentsOf(id, state, asSection)
  if (!shown) return null
  const movable = (node: ReactNode) => (
    <Movable key={id} id={id} spot={spot}>
      {node}
    </Movable>
  )
  return 'row' in shown ? { row: movable(shown.row) } : { section: movable(shown.section) }
}

/** What to show for an entry; null when there's nothing behind it, such as a module's notebook not made yet. */
function contentsOf(id: string, state: SidebarState, asSection: boolean): Shown | null {
  if (PAGES[id]) return { row: <PageRow key={id} id={id} /> }
  if (id === 'tags') return asSection ? { section: <TagsSection key={id} /> } : { row: <ContentsFolder key={id} id={id} /> }
  // Nothing to show until one is saved; Settings says how.
  if (id === 'searches' && !state.searches?.length) return null
  if (id in CONTENTS) {
    const { label, Items } = CONTENTS[id]
    if (!asSection) return { row: <ContentsFolder key={id} id={id} /> }
    return {
      section: (
        <Section key={id} title={label}>
          <Items />
        </Section>
      ),
    }
  }

  const members = state.visibleLinks.filter((link) => linkId(link) === id)
  if (!members.length) return null
  if (id.startsWith('link:')) return { row: <ModuleLink key={id} link={members[0]} size={16} /> }
  const name = id.slice('group:'.length)
  if (asSection)
    return {
      section: (
        <Section key={id} title={name}>
          {members.map((link) => (
            <Movable key={link.label} id={ownId(link)} spot={`group:${name}`}>
              <ModuleLink link={link} size={16} />
            </Movable>
          ))}
        </Section>
      ),
    }
  const Icon = groupIcon(name)
  const inside = members.some(state.onLink)
  return {
    row: (
      <Folder
        key={id}
        icon={<Icon size={16} />}
        label={name}
        // Until it's opened or closed by hand, it's open while one of its pages is.
        open={state.folders.isOpen(id, inside)}
        onToggle={() => state.folders.toggle(id, inside)}
        active={inside}
        count={members.map(state.countOf).find(Boolean)}
      >
        {members.map((link) => (
          <Movable key={link.label} id={ownId(link)} spot={`group:${name}`}>
            <ModuleLink link={link} size={15} />
          </Movable>
        ))}
      </Folder>
    ),
  }
}

function PageRow({ id }: { id: string }) {
  const { pathname, navigate } = useSidebarState()
  const { icon: Icon, label } = PAGES[id]
  const to = `/${id}`
  return (
    <NavItem
      icon={<Icon size={16} />}
      label={label}
      active={pathname === to}
      beside
      onClick={() => navigate(to)}
    />
  )
}

/** The entries that open to more inside them: what's in each, and when the page being looked at is one of those. */
const CONTENTS: Record<
  string,
  { icon: (open: boolean) => ReactNode; label: string; Items: () => ReactNode; inside: (s: SidebarState) => boolean; className?: string }
> = {
  pinned: {
    icon: (open) => <Pin size={16} className={clsx('transition duration-300 ease-spring', open && '-rotate-12 text-accent')} />,
    label: 'Pinned',
    Items: PinnedItems,
    inside: (s) => s.isView('pinned'),
  },
  library: { icon: () => <Library size={16} />, label: 'Library', Items: LibraryItems, inside: (s) => s.onLibrary },
  searches: { icon: () => <Search size={16} />, label: 'Saved searches', Items: SavedSearches, inside: (s) => !!s.nav.q && s.onMain },
  tags: {
    icon: () => <Hash size={16} />,
    label: 'Tags',
    Items: TagChips,
    inside: (s) => s.onMain && !!s.nav.tag,
    className: 'flex flex-wrap gap-1 px-2 pt-1 pb-0.5',
  },
}

function ContentsFolder({ id }: { id: string }) {
  const state = useSidebarState()
  const { icon, label, Items, inside, className } = CONTENTS[id]
  const open = state.folders.isOpen(id)
  return (
    <Folder
      icon={icon(open)}
      label={label}
      open={open}
      onToggle={() => state.folders.toggle(id)}
      active={inside(state)}
      className={className}
    >
      <Items />
    </Folder>
  )
}

function TagsSection() {
  const { nav, onMain, select, folders } = useSidebarState()
  const open = folders.isOpen('tags')
  return (
    <div>
      <button onClick={() => folders.toggle('tags')} className="mb-1 flex w-full items-center gap-1 px-3 group-label hover:text-ink">
        Tags
        <ChevronRight size={12} className={clsx('transition-transform duration-300 ease-spring', open && 'rotate-90')} />
      </button>
      {/* While closed, the tag being browsed stays in view on its own. */}
      {!open && onMain && nav.tag && (
        <div className="flex px-2">
          <TagChip name={nav.tag} active onClick={() => select({ tag: null })} />
        </div>
      )}
      <Collapse open={open} className="flex flex-wrap gap-1 px-2 pb-0.5">
        <TagChips />
      </Collapse>
    </div>
  )
}

/** Entries moved out of the way in Settings, and the way back to that setting. */
function More({ children }: { children: ReactNode }) {
  const { folders, navigate } = useSidebarState()
  return (
    <div data-row="more" data-spot="shown">
      <Folder icon={<Ellipsis size={16} />} label="More" open={folders.isOpen('more')} onToggle={() => folders.toggle('more')} active={false}>
        {children}
        <NavItem
          icon={<SlidersHorizontal size={15} />}
          label="Customise sidebar"
          active={false}
          onClick={() => navigate('/settings?tab=appearance#sidebar')}
        />
      </Folder>
    </div>
  )
}
