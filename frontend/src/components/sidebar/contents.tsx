import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Book, HardDrive, Inbox, NotebookPen, ReceiptText, Search, X } from 'lucide-react'
import { api, type SavedSearch } from '../../api'
import { ItemGlyph } from '../../lib/format'
import type { NavLink } from '../../module'
import Collapse from '../Collapse'
import { Chevron, NavItem, TagChip } from './parts'
import { useSidebarState } from './useSidebar'
import { showError } from '../../lib/showError'
import { sayDone } from '../../lib/undo'

/** A link a module puts in the sidebar, to its notebook or its page. */
export function ModuleLink({ link, size }: { link: NavLink; size: number }) {
  const { linkNotebook, onLink, countOf, select, navigate } = useSidebarState()
  const notebook = linkNotebook(link)
  return (
    <NavItem
      icon={<link.icon size={size} />}
      label={link.label}
      count={countOf(link)}
      active={onLink(link)}
      beside={!notebook}
      onClick={() => (notebook ? select({ notebook }) : navigate(link.to!))}
    />
  )
}

export function PinnedItems() {
  const { pinned, nav, select } = useSidebarState()
  return (
    <>
      {pinned?.map((i) => (
        <NavItem
          key={i.id}
          icon={<ItemGlyph item={i} size={15} />}
          label={i.title || 'Untitled'}
          active={nav.item === i.id}
          beside
          onClick={() => select({ view: 'pinned', item: i.id })}
        />
      ))}
      {pinned?.length === 0 && <p className="px-3 py-1 text-xs text-muted">Nothing pinned yet</p>}
    </>
  )
}

export function LibraryItems() {
  const { caps, stats, nav, onMain, isView, select, receipts } = useSidebarState()
  return (
    <>
      <NavItem icon={<Inbox size={15} />} label="All items" active={isView('all')} onClick={() => select({})} />
      <NavItem icon={<NotebookPen size={15} />} label="Notes" active={isView('notes')} onClick={() => select({ view: 'notes' })} />
      {receipts && (
        <NavItem
          icon={<ReceiptText size={15} />}
          label="Receipts"
          active={onMain && nav.notebook === receipts.id}
          onClick={() => select({ notebook: receipts.id })}
        />
      )}
      <Notebooks />
      {(caps?.gdrive_connected || !!stats?.drive) && (
        <NavItem icon={<HardDrive size={15} />} label="Google Drive" active={isView('drive')} onClick={() => select({ view: 'drive' })} />
      )}
    </>
  )
}

/** The Notebooks page, with the notebooks themselves in a list that opens beneath it. */
function Notebooks() {
  const { nav, pathname, navigate, select, onMain, inKept, receipts, otherNotebooks, folders } = useSidebarState()
  const open = folders.isOpen('notebooks')
  const inOne = onMain && !!nav.notebook && !inKept && nav.notebook !== receipts?.id
  return (
    <>
      <div className="relative">
        <NavItem
          icon={<Book size={15} />}
          label="Notebooks"
          active={pathname === '/notebooks' || (!open && inOne)}
          onClick={() => navigate('/notebooks')}
        />
        <button
          onClick={() => folders.toggle('notebooks')}
          className="tap absolute top-1/2 right-1 -translate-y-1/2 rounded-lg p-1.5 hover:bg-raised md:p-1.25"
          aria-label={open ? 'Hide notebooks' : 'Show notebooks'}
          aria-expanded={open}
        >
          <Chevron open={open} />
        </button>
      </div>
      <Collapse open={open} className="space-y-px pl-4">
        {otherNotebooks?.map((nb) => (
          <NavItem
            key={nb.id}
            icon={<Book size={14} />}
            label={nb.name}
            active={onMain && nav.notebook === nb.id}
            onClick={() => select({ notebook: nb.id })}
          />
        ))}
        {otherNotebooks?.length === 0 && <p className="px-3 py-1 text-xs text-faint">None yet</p>}
      </Collapse>
    </>
  )
}

export function SavedSearches() {
  const { searches, nav, onMain, select } = useSidebarState()
  const qc = useQueryClient()
  const remove = useMutation({
    mutationFn: (s: SavedSearch) => api.deleteSearch(s.id),
    onSuccess: (_, s) => {
      const refresh = () => void qc.invalidateQueries({ queryKey: ['searches'] })
      refresh()
      sayDone(`Removed the search “${s.name}”`, () => api.saveSearch(s.name, s.query), refresh)
    },
    onError: showError,
  })
  return searches?.map((s) => (
    <div key={s.id} className="group relative">
      <NavItem
        icon={<Search size={15} />}
        label={s.name}
        active={onMain && nav.q === s.query && !nav.notebook && !nav.tag && nav.view === 'all'}
        onClick={() => select({ q: s.query })}
      />
      <button
        onClick={() => remove.mutate(s)}
        aria-label={`Remove saved search ${s.name}`}
        className="tap absolute top-1/2 right-2 -translate-y-1/2 rounded-lg p-1 text-faint hover:text-ink on-hover"
      >
        <X size={13} />
      </button>
    </div>
  ))
}

export function TagChips() {
  const { tags, nav, onMain, select } = useSidebarState()
  return (
    <>
      {tags
        ?.filter((t) => t.count > 0)
        .map((t) => (
          <TagChip
            key={t.id}
            name={t.name}
            active={onMain && nav.tag === t.name}
            onClick={() => select({ tag: nav.tag === t.name ? null : t.name })}
          />
        ))}
      {tags?.length === 0 && <p className="px-1 text-xs text-faint">None yet</p>}
    </>
  )
}
