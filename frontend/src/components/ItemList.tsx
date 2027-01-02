import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { ListChecks, Plus, Trash2 } from 'lucide-react'
import { useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { toast } from 'sonner'
import { api } from '../api'
import { ask } from '../lib/ask'
import { keys } from '../lib/keys'
import { IN_DRIVE_TOO, openGoogleFile } from '../lib/driveLinks'
import { useNav, type View } from '../lib/nav'
import { useScrolledHairline } from '../lib/scrolled'
import { openInside } from '../lib/openLink'
import { useLostTouch } from '../lib/reach'
import { openBeside, SideContext } from '../lib/split'
import { tasksOnly } from '../lib/tasks'
import { useIsMobile } from '../lib/useIsMobile'
import { arrowRow, onStop } from '../lib/rows'
import { letterFor, trashPressed, useHints } from '../lib/shortcuts'
import { dialogOpen, takesText, useKeydown } from '../lib/useKeydown'
import { usePullToRefresh } from '../lib/usePullToRefresh'
import BulkBar from './BulkBar'
import { DriveUpload, useDriveUpload } from './drive/upload'
import { SharedFiles, SharedMatches } from './drive/SharedFiles'
import DriveFolderHeader from './list/DriveFolderHeader'
import { CouldntLoad } from './Loading'
import EmptyList from './list/EmptyList'
import { TILE_GRID, useListLayout, useWideList, WIDE_TILE_GRID } from './list/grid'
import { Row, Tile, type Shared } from './list/ItemRow'
import ReceiptSlip from './list/ReceiptSlip'
import SearchButton from './SearchButton'
import SearchBox from './list/SearchBox'
import SearchHits, { useSearchHits } from './list/SearchHits'
import SearchNotes from './list/SearchNotes'
import SortMenu from './list/SortMenu'
import { LIMIT, useListData } from './list/useListData'
import { useSelection } from './list/useSelection'
import MenuButton from './MenuButton'
import { PlaceholderRows } from './Placeholder'
import PullIndicator from './PullIndicator'
import ViewToggle from './ViewToggle'
import { dropFromTidy } from '../lib/tidy'
import { sayDone } from '../lib/undo'

const VIEW_TITLES: Record<View, string> = {
  all: 'All items',
  pinned: 'Pinned',
  notes: 'Notes',
  drive: 'Google Drive',
  trash: 'Trash',
}

const VIEW_SEARCHES: Record<View, string> = {
  all: 'Search everything',
  pinned: 'Search pinned items',
  notes: 'Search notes',
  drive: 'Search Google Drive',
  trash: 'Search trash',
}

export default function ItemList({ onNewNote, newLabel }: { onNewNote: () => void; newLabel: string }) {
  const nav = useNav()
  const qc = useQueryClient()
  const listKey = JSON.stringify(nav.listParams)
  const { browsing, folder, list, items, ...data } = useListData(nav, listKey)
  const lostTouch = useLostTouch() !== 'ok'
  const hits = useSearchHits(nav)
  // A search for tasks alone shows no items.
  const rows = tasksOnly(nav.q) ? [] : items
  const nothing = !rows.length && !hits.tasks.length && !hits.records.length && !folder?.folders.length && !folder?.files.length
  const { selected, selecting, choosing, ...selection } = useSelection(listKey)

  const { Header: NotebookHeader, title: pageTitle, photos, receipts, scope, fallback, grid } = useListLayout()
  const notebooks = useQuery({ queryKey: ['notebooks'], queryFn: api.notebooks })
  const inList = items.length + (folder?.folders.length ?? 0) + (folder?.files.length ?? 0)
  const title = nav.notebook
    ? (notebooks.data?.find((n) => n.id === nav.notebook)?.name ?? 'Notebook')
    : nav.tag
      ? `#${nav.tag}`
      : VIEW_TITLES[nav.view]
  const count = nav.q
    ? `${items.length >= LIMIT ? `${LIMIT}+` : items.length} ${items.length === 1 ? 'result' : 'results'}`
    : // An empty list says so itself.
      !!inList && `${inList}${data.canShowMore ? '+' : ''}`
  // A search stays inside the notebook, tag or view it is made from, and the box says so.
  const searchLabel = nav.notebook || nav.tag ? `Search ${title}` : VIEW_SEARCHES[nav.view]

  const mobile = useIsMobile()
  // Clearing the box to type something else keeps it there.
  const place = [nav.view, nav.notebook, nav.tag].join()
  const [searchedIn, setSearchedIn] = useState<string | null>(null)
  if (nav.q && searchedIn !== place) setSearchedIn(place)
  const inSide = useContext(SideContext)
  // Icons with nothing open fill the page on desktop; with a note open they sit two abreast in the column.
  const wide = useWideList()

  // Refetches everything on screen; the minimum time keeps the spinner from flashing.
  // Only what the list shows: the sidebar's suggestion queries are slow and refresh on their own.
  const { hairline, onScroll } = useScrolledHairline()
  const ptr = usePullToRefresh<HTMLDivElement>(() =>
    Promise.all([
      ...['items', 'stats', 'notebooks', 'tags', 'reminders', 'item'].map((k) => qc.invalidateQueries({ queryKey: [k] })),
      new Promise((r) => setTimeout(r, 500)),
    ]),
  )

  const clickRow = (e: React.MouseEvent, id: string) => {
    // With a note open on desktop, ⌘-click (Ctrl-click) opens another beside it instead of starting a selection.
    if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !choosing && !mobile && !inSide && nav.item && nav.item !== id) {
      if (nav.q) void api.searchOpened(nav.q, id)
      openBeside(`/?item=${id}`)
      return
    }
    const ids = items.map((i) => i.id)
    if (selection.click(e, id, ids)) return
    if (nav.q) void api.searchOpened(nav.q, id)
    const { email, drive } = items.find((i) => i.id === id) ?? {}
    if (openGoogleFile(drive)) return
    // An email opens over the list, or as its text when the Email module is off.
    if (!email || !openInside(email.link)) nav.go({ item: id })
  }

  const uploadToDrive = useDriveUpload(folder)

  const trashRow = async (id: string) => {
    const refresh = () => {
      qc.invalidateQueries({ queryKey: ['items'] })
      qc.invalidateQueries({ queryKey: ['stats'] })
      qc.invalidateQueries({ queryKey: ['item', id] })
    }
    try {
      await api.trash(id)
    } catch (e) {
      toast.error('Couldn’t move it to trash', { description: (e as Error).message })
      return
    }
    if (nav.item === id) nav.go({ item: null })
    dropFromTidy(qc, [id])
    refresh()
    sayDone('Moved to trash', () => api.restore(id), refresh, items.find((i) => i.id === id)?.drive?.can_edit ? IN_DRIVE_TOO : undefined)
  }

  // Inside a notebook or tag, its name and any tag that everything here has go without saying.
  const everyTag = nav.notebook || nav.tag ? (rows[0]?.tags.filter((t) => rows.every((r) => r.tags.includes(t))).join('\n') ?? '') : ''
  const inNotebook = !!nav.notebook
  const shared = useMemo<Shared>(() => ({ notebook: inNotebook, tags: everyTag.split('\n') }), [inNotebook, everyTag])

  // The rows are memoised, so what they call has to stay the same function from one render to the next.
  const actions = useRef({ clickRow, trashRow })
  useEffect(() => {
    actions.current = { clickRow, trashRow }
  })
  const onRowClick = useCallback((e: React.MouseEvent, id: string) => actions.current.clickRow(e, id), [])
  const onTrash = useCallback((id: string) => void actions.current.trashRow(id), [])

  const rowTrash = choosing || nav.view === 'trash' ? undefined : onTrash

  const newNoteKeys = useHints().hint('app.note')
  const cursor = useRef({ id: null as string | null, at: 0 })

  /** Opens the next or previous item in the list, keeping it in view. */
  const step = (delta: 1 | -1) => {
    if (!items.length) return
    // The URL updates a moment later, so a held-down key would otherwise keep landing on the same item.
    const current = Date.now() - cursor.current.at < 500 ? cursor.current.id : nav.item
    const at = items.findIndex((i) => i.id === current)
    const next = items[at < 0 ? 0 : Math.min(items.length - 1, Math.max(0, at + delta))]
    cursor.current = { id: next.id, at: Date.now() }
    nav.go({ item: next.id }, { replace: true })
    requestAnimationFrame(() => document.querySelector(`[data-item-row="${next.id}"]`)?.scrollIntoView({ block: 'nearest' }))
  }

  const openFirst = () => {
    // Not while the list still shows the previous search's results.
    if (!items[0] || nav.item || data.stale) return
    if (nav.q) void api.searchOpened(nav.q, items[0].id)
    if (!openGoogleFile(items[0].drive)) nav.go({ item: items[0].id })
  }

  /** Trashes the open item and opens the next one. */
  const trashOpen = () => {
    const id = nav.item
    if (!id || nav.view === 'trash') return
    const at = items.findIndex((i) => i.id === id)
    const next = at < 0 ? undefined : (items[at + 1] ?? items[at - 1])
    void trashRow(id).then(() => next && !next.email && nav.go({ item: next.id }))
  }

  // j/k and the arrow keys move through the list, and Cmd/Ctrl+Backspace trashes the open item.
  useKeydown((e) => {
    if (takesText(e.target)) return
    const letter = letterFor(e, 'lists', 'jk')
    if (trashPressed(e)) {
      if (dialogOpen()) return
      e.preventDefault()
      return trashOpen()
    }
    if (!letter && (e.metaKey || e.ctrlKey)) return
    const delta = e.key === 'ArrowDown' || letter === 'j' ? 1 : e.key === 'ArrowUp' || letter === 'k' ? -1 : 0
    // On a row of the side page, the keys move through that page instead.
    // Filling the page as pictures, they're moved through before one is opened, like any other list.
    if (!delta || !items.length || (e.altKey && !letter) || dialogOpen() || wide) return
    // With the focus on something else, such as the page beside it or a button above the list, the keys are for that.
    const picked = onStop()
    if (e.defaultPrevented || (picked && !picked.closest('[data-item-row]'))) return
    // Up from the first, to what is above the list.
    if (delta < 0 && items[0]?.id === nav.item && !e.repeat) {
      const row = document.querySelector(`[data-item-row="${nav.item}"]`)?.querySelector<HTMLElement>('button, a[href]')
      if (row) return void (row.focus({ preventScroll: true }), arrowRow('ArrowUp') && e.preventDefault())
    }
    e.preventDefault()
    step(delta)
  })

  return (
    <section
      data-selecting={choosing || undefined}
      data-page={wide || undefined}
      role={wide || mobile ? 'main' : undefined}
      aria-label={pageTitle ?? title}
      data-part
      onDrop={(e) => {
        // Files dropped on a Drive folder go in it, rather than into Harbour's own library.
        if (!folder?.can.add || !e.dataTransfer.files.length) return
        e.preventDefault()
        uploadToDrive(Array.from(e.dataTransfer.files))
      }}
      className={clsx('flex w-full shrink-0 flex-col border-line md:border-r md:bg-bg', receipts ? 'bg-bg' : 'bg-panel', wide ? 'md:w-full' : 'md:w-[340px]')}
    >
      <header
        className={clsx('space-y-3 px-4 pt-[calc(0.75rem+env(safe-area-inset-top))] pb-3 transition-[border-color] md:pt-4', hairline)}
      >
        {selected.size > 0 ? (
          <BulkBar
            ids={[...selected]}
            inTrash={nav.view === 'trash'}
            driveIds={folder?.can.add ? items.flatMap((i) => (selected.has(i.id) && i.drive ? i.drive.id : [])) : []}
            inDrive={items.filter((i) => selected.has(i.id) && i.drive?.can_edit).length}
            chosen={items.filter((i) => selected.has(i.id))}
            onDone={selection.clear}
          />
        ) : (
          // With large text the buttons go under the title rather than squeeze it out.
          <div className="flex flex-wrap items-center gap-2">
            <MenuButton />
            <h1 className="page-title max-w-max min-w-0 flex-1 basis-24 truncate">{pageTitle ?? title}</h1>
            <span className="text-sm whitespace-nowrap text-faint">{count}</span>
            <div className="ml-auto flex gap-1">
              {nav.view === 'trash' ? (
                items.length > 0 && <EmptyTrash />
              ) : folder?.can.add ? (
                <DriveUpload folder={folder} />
              ) : nav.view === 'drive' ? null : (
                <button
                  onClick={onNewNote}
                  title={newNoteKeys ? `${newLabel} (${keys(newNoteKeys)})` : newLabel}
                  className="press hidden size-8 place-items-center rounded-full text-muted transition hover:bg-raised hover:text-ink md:grid"
                >
                  <Plus size={16} />
                </button>
              )}
              {nav.view !== 'drive' && !nothing && <SortMenu sort={nav.sort} searching={!!nav.q} onChange={(sort) => nav.go({ sort })} />}
              {!nothing && <ViewToggle scope={scope} fallback={fallback} />}
              {items.length > 0 && (
                <button
                  onClick={selecting ? selection.clear : selection.start}
                  title={`Select items (or ${keys('⌘click')})`}
                  aria-label="Select items"
                  className={clsx(
                    'press tap relative grid size-8 place-items-center rounded-full transition hover:bg-raised hover:text-ink',
                    selecting ? 'text-accent' : 'text-muted',
                  )}
                >
                  <ListChecks className="size-5 md:size-4" />
                </button>
              )}
              {mobile && <SearchButton />}
            </div>
          </div>
        )}
        {NotebookHeader && selected.size === 0 && <NotebookHeader />}
        {/* On a phone the magnifier opens the one search, and the box shows only what it found here. */}
        {(!mobile || nav.q || searchedIn === place) && (
          <SearchBox
            label={searchLabel}
            wide={wide}
            onStep={(by) => (wide ? by > 0 && arrowRow('ArrowDown') : step(by))}
            onEnter={openFirst}
          />
        )}
      </header>

      <div
        ref={ptr.ref}
        onScroll={onScroll}
        className="flex-1 overflow-y-auto overscroll-y-contain px-2 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pb-4"
      >
        <PullIndicator {...ptr} />
        {nav.q && <SearchNotes list={list} />}
        {data.savedOnly && lostTouch && <p className="px-3 pb-2 text-xs text-muted">Offline, so this only shows what’s kept on this device.</p>}
        {folder && <DriveFolderHeader data={folder} grid={grid} wide={wide} onOpen={(id) => nav.go({ folder: id, item: null })} />}
        {data.loading && <PlaceholderRows rows={5} lines={3} className="px-2 pt-1" />}
        {data.error && <CouldntLoad what="this list" error={data.error} retry={() => data.retry()} />}
        {nothing && !data.loading && !data.error && (
          <EmptyList q={nav.q} view={nav.view} whole={!nav.notebook && !nav.tag && !data.savedOnly} newLabel={newLabel} />
        )}
        <SearchHits {...hits} />
        {receipts ? (
          <ul className={clsx('animate-fade px-2 pt-2', grid ? clsx('items-start', wide ? WIDE_TILE_GRID : TILE_GRID) : 'space-y-3')}>
            {rows.map((item) => {
              const same = {
                item,
                active: !choosing && item.id === nav.item,
                selected: choosing ? selected.has(item.id) : undefined,
                onClick: onRowClick,
                query: list?.corrected || nav.q,
                shared,
              }
              // One still being read, or written over by hand, isn't laid out as a receipt.
              if (!item.receipt) return grid ? <Tile key={item.id} {...same} stepped={wide} /> : <Row key={item.id} {...same} onTrash={rowTrash} />
              return <ReceiptSlip key={item.id} {...same} receipt={item.receipt} small={grid} stepped={wide} onTrash={grid ? undefined : rowTrash} />
            })}
          </ul>
        ) : grid ? (
          <ul className={clsx('animate-fade px-1 pt-1', wide ? WIDE_TILE_GRID : TILE_GRID)}>
            {rows.map((item) => (
              <Tile
                key={item.id}
                item={item}
                active={!choosing && item.id === nav.item}
                selected={choosing ? selected.has(item.id) : undefined}
                onClick={onRowClick}
                query={list?.corrected || nav.q}
                shared={shared}
                photo={photos}
                stepped={wide}
              />
            ))}
          </ul>
        ) : (
          <ul className="animate-fade max-md:divide-y max-md:divide-line/60 md:space-y-1">
            {rows.map((item) => (
              <Row
                key={item.id}
                item={item}
                active={!choosing && item.id === nav.item}
                selected={choosing ? selected.has(item.id) : undefined}
                onClick={onRowClick}
                onTrash={rowTrash}
                shared={shared}
                query={list?.corrected || nav.q}
              />
            ))}
          </ul>
        )}
        {folder && <SharedFiles files={folder.files} />}
        {nav.view === 'drive' && nav.q && <SharedMatches q={nav.q} />}
        {data.canShowMore && (
          <button onClick={data.showMore} disabled={data.loadingMore} className="btn-text mx-auto mt-2 mb-4 block">
            {data.loadingMore ? 'Loading…' : 'Show more'}
          </button>
        )}
      </div>
    </section>
  )
}

function EmptyTrash() {
  const qc = useQueryClient()
  const empty = useMutation({
    mutationFn: api.emptyTrash,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['items'] })
      qc.invalidateQueries({ queryKey: ['stats'] })
      toast.success('Trash emptied')
    },
  })
  const confirm = async () => {
    const sure = await ask({
      title: 'Empty the trash?',
      body: 'Everything in it is deleted for good.',
      action: 'Empty trash',
      danger: true,
    })
    if (sure) empty.mutate()
  }
  return (
    <button
      onClick={confirm}
      className="flex items-center gap-1 rounded-full px-3 py-2 text-sm text-danger hover:bg-danger-soft md:px-2 md:py-1 md:text-xs"
    >
      <Trash2 size={13} /> Empty
    </button>
  )
}
