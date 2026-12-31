import { closeOver, readOver, topOver } from '../lib/over'
import { topmost } from '../lib/rows'
import { searchBehind, type LeftSearch } from '../lib/searchReturn'
import { sheetsOpen } from '../lib/useKeydown'
import { useFollowShortcuts, useHints } from '../lib/shortcuts'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ListChecks, NotebookPen, Users } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api'
import AddMenu from '../components/AddMenu'
import CommandPalette from '../components/CommandPalette'
import DropZone from '../components/DropZone'
import Meetings from '../components/Meetings'
import OfflineNotice from '../components/OfflineNotice'
import PlusStar from '../components/PlusStar'
import QuickAddDialog from '../components/QuickAddDialog'
import ScanTasks from '../components/ScanTasks'
import ShareConfirm from '../components/ShareConfirm'
import Shortcuts from '../components/Shortcuts'
import Sidebar from '../components/Sidebar'
import SidePage from '../components/SidePage'
import AddAnything from '../components/AddAnything'
import Welcome from '../components/welcome/Welcome'
import { useAddFor, useFloatingAdd, type AddHere } from '../lib/addHere'
import type { Adds } from '../lib/adds'
import { DrawerContext } from '../lib/drawer'
import { useTrackHistory } from '../lib/history'
import { startMeeting } from '../lib/meetings'
import { onBackButton } from '../lib/native'
import { useNav } from '../lib/nav'
import { onMove, STILL } from '../lib/pageMotion'
import { useNotifications } from '../lib/notify'
import { usePhoneContacts } from '../lib/phoneContacts'
import { questionIn, type QuickAction } from '../lib/quickActions'
import { canScan } from '../lib/scanner'
import { SearchContext } from '../lib/search'
import { collapseSidebar, useSidebarMode } from '../lib/sidebarMode'
import { useSplit } from '../lib/split'
import { useRefreshOnNewDay } from '../lib/today'
import { useIsMobile } from '../lib/useIsMobile'
import { hearsCommands } from '../lib/hears'
import { useLatest } from '../lib/useLatest'
import { useModules } from '../modules'
import { DesktopSidebar } from './DesktopSidebar'
import { Drawer } from './Drawer'
import { PageRoutes, type RouteProps } from './PageRoutes'
import { Stage } from './Stage'
import { Overlays } from './Overlays'
import { PageName, SkipToPage } from './PageName'
import { capitalised, useCreate } from './useCreate'
import { addressOf, useGoTo, useQuickActions } from './useQuickActions'
import { closeMenu } from '../lib/openMenu'
import { useOpenLinks } from './useOpenLinks'
import { useScanning } from './useScanning'
import { useShares } from './useShares'
import { placesToGo } from './places'
import { useGoKeys, useMacAppEvents, useShortcutKeys } from './useShortcutKeys'
import { useUpload } from './useUpload'

/** Closes what's open over the page with Android's back button. `close` returns false when nothing was. */
function useCloseOnBack(close: () => boolean) {
  const latest = useLatest(close)
  useEffect(() => {
    const stop = onBackButton(() => latest.current())
    return () => {
      stop.then((remove) => remove())
    }
  }, [latest])
}

// Pages with no button to add things on a phone, as well as those about a person or place.
const WITHOUT_ADD_BUTTON = ['/settings', '/ask', '/duplicates', '/tidy']

/** The app once signed in: the sidebar, the page, and everything that opens over them. */
export function Shell() {
  const nav = useNav()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false }).data
  const qc = useQueryClient()
  const navigate = useNavigate()
  const location = useLocation()
  const mobile = useIsMobile()
  const floatingAdd = useFloatingAdd()
  const { addLinks, links } = useModules()
  const split = useSplit()
  const sidebarMode = useSidebarMode()
  useNotifications()
  useTrackHistory()
  useRefreshOnNewDay(() => void qc.invalidateQueries())
  useOpenLinks()
  useFollowShortcuts()
  usePhoneContacts()
  const { modules } = useModules()

  const [paletteOpen, setPaletteOpen] = useState(false)
  const [addingTask, setAddingTask] = useState(false)
  const [quickAdding, setQuickAdding] = useState<{ speak: boolean } | null>(null)
  const [showShortcuts, setShowShortcuts] = useState(false)
  const [addOpen, setAddOpen] = useState(false)
  // The drawer belongs to the page it was opened on, so any navigation closes it.
  const [drawerKey, setDrawerKey] = useState<string | null>(null)
  const drawerOpen = drawerKey === location.key
  // It slides away as soon as somewhere is chosen, rather than once the page there is up.
  useEffect(
    () =>
      onMove(() => {
        setDrawerKey(null)
        return false
      }),
    [],
  )

  const addTask = () => setAddingTask(true)
  const quickAdd = () => setQuickAdding({ speak: false })
  // The page the search was opened from: what it holds comes first.
  const [searchFrom, setSearchFrom] = useState('/home')
  // A search to go back to, just as it was left.
  const [searchLeft, setSearchLeft] = useState<LeftSearch | null>(null)
  const openSearch = useCallback((from: string, left: LeftSearch | null = null) => {
    setSearchFrom(from)
    setSearchLeft(left)
    setPaletteOpen(true)
  }, [])
  const here = useLatest(location.pathname + location.search)
  const openPalette = useCallback(() => openSearch(here.current), [openSearch, here])
  const backToSearch = () => {
    const left = searchBehind()
    const over = topOver()
    // Not away from a form being filled in, or from a menu or a sheet that isn't what the search opened.
    if (
      !left ||
      !over ||
      paletteOpen ||
      sheetsOpen(true) > readOver(location.search).stack.length ||
      topmost()?.querySelector('form, [contenteditable="true"]')
    )
      return false
    closeOver(navigate, over)
    openSearch(left.from, left)
    return true
  }
  const quickSpeak = hearsCommands(caps) ? () => setQuickAdding({ speak: true }) : undefined

  const { creators, newNote, noteHere, inReceipts, plainNote, tappedNote } = useCreate(nav, caps)
  const { upload, uploading } = useUpload(nav, !!caps?.scan_tasks, inReceipts)
  const { scan, scanning, scanTasks, taskScan, closeTaskScan } = useScanning(upload, !!caps?.scan_tasks)
  const { pendingShare, saveShare, cancelShare } = useShares(nav, upload)

  const goTo = useGoTo(nav, caps)
  useQuickActions((action: QuickAction) => {
    setAddOpen(false)
    setDrawerKey(null)
    const to = caps && addressOf(action, caps)
    // Coming from the phone's home screen, there is no page to move from.
    if (to) navigate(to, { state: STILL })
    else if (questionIn(action)) navigate('/ask', { state: { ...STILL, write: questionIn(action) } })
    else if (action === 'task') addTask()
    else if (action === 'note') void tappedNote()
    // Older APKs have a button for voice memos, which speaking has replaced.
    else if (action === 'speak' || action === 'record') (quickSpeak ?? quickAdd)()
    else if (action === 'scan' && canScan) scan()
    else if (action.startsWith('go.')) goTo(action.slice(3))
  })
  useCloseOnBack(() => {
    if (closeMenu()) return true
    if (paletteOpen) setPaletteOpen(false)
    else if (addOpen) setAddOpen(false)
    else if (drawerOpen) setDrawerKey(null)
    else return false
    return true
  })

  const focused = !mobile && location.pathname === '/' && nav.focus && !!nav.item
  const leaveFocus = () => {
    if (!focused) return false
    ;(document.activeElement as HTMLElement | null)?.blur()
    nav.go({}, { replace: true })
    return true
  }
  useMacAppEvents(openPalette)

  const { hint } = useHints()
  const adds: Adds = {
    main: [
      // Where new notes are recipes or receipts, those are offered by name and this is still a note.
      { icon: NotebookPen, label: 'Note', run: () => void (noteHere === 'Note' ? newNote() : plainNote()), keys: hint('app.note') },
      { icon: ListChecks, label: 'Task', run: addTask, keys: hint('app.task') },
      ...addLinks.map(({ icon, label, to }) => ({ icon, label, run: () => navigate(to) })),
      { icon: PlusStar, label: 'Quick add', run: quickAdd, keys: hint('app.ai'), strong: true },
    ],
    more: [...creators, { icon: Users, label: 'Record meeting', run: () => startMeeting() }],
    onFiles: (files) => void upload(files),
    onScan: canScan ? () => void scan() : undefined,
  }
  // On a list of notes the + adds to it; other pages say for themselves.
  const pageAdds = useAddFor(location.pathname)
  const keptHere = links.find((l) => l.notebook && l.alsoOn?.includes(location.pathname))?.notebook
  const kindHere = creators.find((k) => k.notebook && k.notebook === keptHere)
  const addHere: AddHere | undefined =
    location.pathname === '/' && nav.view !== 'drive'
      ? { label: noteHere, run: () => void newNote() }
      : (pageAdds ?? (kindHere && { label: capitalised(kindHere.noun), run: kindHere.run }))

  const places = placesToGo({ nav, caps, modules, goTo, openSettings: () => navigate('/settings') }).map((p) => ({
    ...p,
    run: () => {
      setShowShortcuts(false)
      p.run()
    },
  }))
  useGoKeys(places, showShortcuts)
  useShortcutKeys({
    leaveFocus,
    toggleShortcuts: () => setShowShortcuts((s) => !s),
    togglePalette: () => (paletteOpen ? setPaletteOpen(false) : openPalette()),
    newNote,
    quickSpeak,
    addTask,
    quickAdd,
    backToSearch,
    addHere: nav.view === 'trash' ? undefined : addHere?.run,
  })

  const newLabel = `New ${noteHere.toLowerCase()}`
  const sidebar = (
    <Sidebar
      onNewNote={newNote}
      newLabel={newLabel}
      adds={adds}
      onSearch={openPalette}
      onCollapse={!mobile && sidebarMode === 'expanded' ? collapseSidebar : undefined}
    />
  )
  const routeProps: RouteProps = {
    newNote,
    newLabel,
    addReceipt: inReceipts ? { onFiles: adds.onFiles, onScan: adds.onScan } : undefined,
    onScanList: scanTasks,
    focused,
    leaveFocus,
  }
  const addButton =
    floatingAdd &&
    !nav.item &&
    nav.view !== 'trash' &&
    !WITHOUT_ADD_BUTTON.includes(location.pathname) &&
    !location.pathname.startsWith('/about/')

  return (
    <SearchContext.Provider value={openSearch}>
      <DrawerContext.Provider value={() => setDrawerKey(location.key)}>
        <DropZone onFiles={upload}>
          <SkipToPage />
          <PageName />
          <div className="flex h-full overflow-hidden">
            {mobile ? (
              <Drawer open={drawerOpen} onClose={() => setDrawerKey(null)}>
                {sidebar}
              </Drawer>
            ) : (
              <DesktopSidebar sidebar={sidebar} adds={adds} onSearch={openPalette} />
            )}
            <Stage {...routeProps} />
            {!mobile && split.url && (
              <SidePage key={split.opened} split={split} onOpenMain={(url) => navigate(url)}>
                <PageRoutes {...routeProps} side />
              </SidePage>
            )}
          </div>
          <OfflineNotice />
          <CommandPalette
            open={paletteOpen}
            from={searchFrom}
            left={searchLeft}
            onOpenChange={setPaletteOpen}
            onNewNote={newNote}
            creators={creators}
            onAddTask={addTask}
            onQuickAdd={quickAdd}
            onShortcuts={() => setShowShortcuts(true)}
          />
          {pendingShare && <ShareConfirm share={pendingShare} onSave={() => saveShare(pendingShare)} onCancel={cancelShare} />}
          <Meetings offer={!!caps?.transcription} />
          {quickAdding && <AddAnything speak={quickAdding.speak} onClose={() => setQuickAdding(null)} />}
          {taskScan && <ScanTasks file={taskScan} onClose={closeTaskScan} />}
          {addingTask && <QuickAddDialog onClose={() => setAddingTask(false)} />}
          {showShortcuts && <Shortcuts places={places} onClose={() => setShowShortcuts(false)} />}
          <Overlays />
          {modules.map((m) => m.Overlay && <m.Overlay key={m.name} />)}
          <Welcome />
          {addButton && <AddMenu open={addOpen} onOpenChange={setAddOpen} busy={scanning || uploading} adds={adds} here={addHere} />}
        </DropZone>
      </DrawerContext.Provider>
    </SearchContext.Provider>
  )
}
