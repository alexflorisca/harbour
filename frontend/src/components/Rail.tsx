import { useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { House, Inbox, NotebookPen, PanelLeftOpen, Pin, Search, Settings } from 'lucide-react'
import type { ReactNode } from 'react'
import { useSplitNavigate } from '../lib/split'
import { useBesideMenu } from './BesideMenu'
import { Logo } from './Logo'
import { RailAddButton } from './sidebar/AddButton'
import type { Adds } from '../lib/adds'
import { api } from '../api'
import { useNav } from '../lib/nav'
import { useModules } from '../modules'
import { keys } from '../lib/keys'
import { useHints } from '../lib/shortcuts'
import { arrange, linkId, ordered, shownLinks, sidebarEntries, useSidebarLayout } from '../lib/sidebar'

/** The sidebar reduced to its main places, shown on desktop when the sidebar is set to icons. */
export default function Rail({ onExpand, adds, onSearch }: { onExpand: () => void; adds: Adds; onSearch: () => void }) {
  const nav = useNav()
  const searchKeys = useHints().hint('app.search')
  const navigate = useSplitNavigate()
  const { pathname } = useLocation()
  const beside = useBesideMenu()
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats })
  const isView = (v: string) => pathname === '/' && nav.view === v && !nav.notebook && !nav.tag
  // The rail follows the sidebar's order, and leaves out what the sidebar hides.
  const layout = useSidebarLayout()
  const links = shownLinks(useModules().links, layout)
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const ids = sidebarEntries(links, caps.data).map((e) => e.id)
  const order = ordered(ids, layout)
  const hidden = arrange(ids, layout).hidden
  const places: { id: string; node: ReactNode }[] = [
    { id: 'home', node: <RailButton key="home" icon={<House size={17} />} label="Home" active={pathname === '/home'} onClick={() => navigate('/home')} /> },
    ...links
      .filter((l) => l.rail && l.to)
      .map((l) => ({
        id: linkId(l),
        node: (
          <RailButton
            key={l.label}
            icon={<l.icon size={17} />}
            label={l.label}
            active={pathname.startsWith(l.to!)}
            dot={l.to === '/tasks' && !!stats.data?.tasks_due}
            onClick={() => navigate(l.to!)}
          />
        ),
      })),
    {
      id: 'pinned',
      node: (
        <RailButton
          key="pinned"
          icon={<Pin size={17} />}
          label="Pinned"
          place={false}
          active={isView('pinned')}
          onClick={() => nav.go({ view: 'pinned', item: null })}
        />
      ),
    },
    {
      id: 'library',
      node: (
        <RailButton
          key="all"
          icon={<Inbox size={17} />}
          label="All items"
          place={false}
          active={isView('all')}
          onClick={() => nav.go({ view: 'all', notebook: null, tag: null, q: '', item: null })}
        />
      ),
    },
    {
      id: 'library',
      node: (
        <RailButton
          key="notes"
          icon={<NotebookPen size={17} />}
          label="Notes"
          place={false}
          active={isView('notes')}
          onClick={() => nav.go({ view: 'notes', item: null })}
        />
      ),
    },
  ]
  return (
    <aside
      {...beside.handlers}
      aria-label="Places"
      className="flex w-14 shrink-0 animate-fade flex-col items-center gap-1 overflow-y-auto border-r border-line bg-bg py-3 [scrollbar-width:none] *:shrink-0"
    >
      <button
        onClick={onExpand}
        title="Show the sidebar"
        aria-label="Show the sidebar"
        className="group press relative mb-2 grid size-9 place-items-center rounded-lg hover:bg-raised"
      >
        <Logo className="transition-opacity group-hover:opacity-0" />
        <PanelLeftOpen size={17} className="absolute text-muted opacity-0 transition-opacity group-hover:opacity-100" />
      </button>
      <RailAddButton adds={adds} />
      <RailButton
        icon={<Search size={17} />}
        label={searchKeys ? `Search (${keys(searchKeys)})` : 'Search'}
        onClick={onSearch}
        place={false}
      />
      <span className="my-2 h-px w-6 bg-line" />
      {places
        .filter((p) => !hidden.includes(p.id))
        .sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id))
        .map((p) => p.node)}
      <span className="flex-1" />
      <RailButton icon={<Settings size={17} />} label="Settings" active={pathname === '/settings'} onClick={() => navigate('/settings')} />
      {beside.menu}
    </aside>
  )
}

function RailButton({
  icon,
  label,
  active,
  dot,
  onClick,
  place = true,
}: {
  icon: ReactNode
  label: string
  active?: boolean
  dot?: boolean
  onClick: () => void
  /** A place that can open side by side, unlike Search. */
  place?: boolean
}) {
  return (
    <button
      onClick={onClick}
      data-nav={place ? '' : undefined}
      title={label}
      aria-label={label}
      aria-current={active ? 'page' : undefined}
      className={clsx(
        'press relative grid size-9 place-items-center rounded-lg transition',
        active ? 'bg-accent-soft text-accent' : 'text-muted hover:bg-raised hover:text-ink',
      )}
    >
      {icon}
      {dot && <span className="absolute top-1.5 right-1.5 size-1.5 rounded-full bg-accent" />}
    </button>
  )
}
