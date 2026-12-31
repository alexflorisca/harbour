import { Search } from 'lucide-react'
import { keys } from '../lib/keys'
import { useHints } from '../lib/shortcuts'
import { useBesideMenu } from './BesideMenu'
import type { Adds } from '../lib/adds'
import { AddButton } from './sidebar/AddButton'
import { EntriesNav } from './sidebar/EntriesNav'
import { Entries } from './sidebar/Entries'
import { Footer } from './sidebar/Footer'
import { Header } from './sidebar/Header'
import { SidebarContext, useSidebar } from './sidebar/useSidebar'

interface Props {
  onNewNote: () => void
  /** What that makes on this page, as on its button. */
  newLabel: string
  adds: Adds
  onSearch: () => void
  /** Shrinks the sidebar to icons; absent when that isn't on offer. */
  onCollapse?: () => void
}

export default function Sidebar({ onNewNote, newLabel, adds, onSearch, onCollapse }: Props) {
  const state = useSidebar()
  const searchKeys = useHints().hint('app.search')
  const beside = useBesideMenu()
  return (
    <SidebarContext.Provider value={state}>
      <aside
        aria-label="Sidebar"
        {...beside.handlers}
        className="flex w-full shrink-0 flex-col border-r border-line bg-bg pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)] pl-[env(safe-area-inset-left)] md:w-60 md:pt-0 md:pb-0 md:pl-0 short:overflow-y-auto"
      >
        <Header onCollapse={onCollapse} />

        <div className="hidden space-y-2 px-3 md:block">
          <AddButton onNewNote={onNewNote} label={newLabel} adds={adds} />
          <button
            onClick={onSearch}
            className="flex w-full items-center gap-2 rounded-lg border border-line bg-panel px-3 py-1.5 text-sm text-faint transition hover:border-faint"
          >
            <Search size={14} />
            <span>Search</span>
            {searchKeys && <kbd className="ml-auto rounded bg-raised px-1.5 text-2xs text-muted touch:hidden">{keys(searchKeys)}</kbd>}
          </button>
        </div>

        <EntriesNav className="mt-4 flex-1 select-none [-webkit-touch-callout:none] space-y-5 overflow-y-auto px-2 pb-4 short:flex-none short:overflow-visible">
          <Entries />
        </EntriesNav>

        <Footer />
        {beside.menu}
      </aside>
    </SidebarContext.Provider>
  )
}
