import { useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { ChevronDown, ChevronLeft, House, PanelLeft, Sparkles, X, type LucideIcon } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  MemoryRouter,
  UNSAFE_LocationContext,
  UNSAFE_NavigationContext,
  UNSAFE_RouteContext,
  useLocation,
  useNavigate,
  useNavigationType,
} from 'react-router-dom'
import { api } from '../api'
import { closeBeside, keepSideUrl, setSplitWidth, SideContext, SPLIT_MIN, type Split } from '../lib/split'
import { useModules } from '../modules'
import ErrorBoundary from './ErrorBoundary'
import { pageName } from './HistoryButtons'
import { useEscape } from '../lib/useKeydown'

/** Room always left for the main page. */
const MAIN_MIN = 560

/**
 * The page open beside the main one on desktop. It has a history of its own, so moving about in it never changes
 * the main page or its address. `children` are the app's pages, rendered against the side page's address.
 */
export default function SidePage({
  split,
  onOpenMain,
  children,
}: {
  split: Split
  /** Moves the side page's address to the main page. */
  onOpenMain: (url: string) => void
  children: ReactNode
}) {
  const [width, setWidth] = useState(split.width)
  const maxWidth = () => Math.max(SPLIT_MIN, window.innerWidth - MAIN_MIN)
  const [dragging, setDragging] = useState(false)

  const startDrag = (e: React.PointerEvent) => {
    e.preventDefault()
    const startX = e.clientX
    const startWidth = width
    let last = startWidth
    setDragging(true)
    const move = (ev: PointerEvent) => {
      last = Math.min(maxWidth(), Math.max(SPLIT_MIN, startWidth + startX - ev.clientX))
      setWidth(last)
    }
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      setDragging(false)
      setSplitWidth(last)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }

  return (
    <section
      aria-label="Side by side"
      data-part
      style={{ width: Math.min(width, maxWidth()) }}
      className={clsx('relative flex shrink-0 animate-fade flex-col border-l border-line bg-panel', dragging && 'select-none')}
    >
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize the side page"
        title="Drag to resize"
        tabIndex={0}
        aria-valuenow={Math.round(width)}
        aria-valuemin={SPLIT_MIN}
        aria-valuemax={Math.round(maxWidth())}
        onKeyDown={(e) => {
          const by = { ArrowLeft: 40, ArrowRight: -40 }[e.key]
          if (!by) return
          e.preventDefault()
          e.stopPropagation()
          const to = Math.min(maxWidth(), Math.max(SPLIT_MIN, width + by))
          setWidth(to)
          setSplitWidth(to)
        }}
        onPointerDown={startDrag}
        onDoubleClick={() => {
          setWidth(SPLIT_MIN + 120)
          setSplitWidth(SPLIT_MIN + 120)
        }}
        className={clsx(
          'absolute inset-y-0 -left-1 z-20 w-2 cursor-col-resize transition-colors hover:bg-accent/20',
          dragging && 'bg-accent/30',
        )}
      />
      {/* The main router's context is cleared here so the side page can have its own. */}
      <UNSAFE_LocationContext.Provider value={null as never}>
        <UNSAFE_NavigationContext.Provider value={null as never}>
          <UNSAFE_RouteContext.Provider value={{ outlet: null, matches: [], isDataRoute: false }}>
            <MemoryRouter initialEntries={[split.url ?? '/tasks']}>
              <SideContext.Provider value={true}>
                <SideBar onOpenMain={onOpenMain} />
                <div className="relative flex min-h-0 flex-1 overflow-hidden">
                  <ErrorBoundary resetKey={split.opened.toString()}>{children}</ErrorBoundary>
                </div>
              </SideContext.Provider>
            </MemoryRouter>
          </UNSAFE_RouteContext.Provider>
        </UNSAFE_NavigationContext.Provider>
      </UNSAFE_LocationContext.Provider>
    </section>
  )
}

/** The side page's own bar: back, which page it shows, open it as the main page, and close. */
function SideBar({ onOpenMain }: { onOpenMain: (url: string) => void }) {
  const location = useLocation()
  const type = useNavigationType()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const url = location.pathname + location.search
  // How many steps back the side page can go: its history starts at the page it was opened on.
  const [depth, setDepth] = useState(0)
  const key = useRef(location.key)
  useEffect(() => {
    if (key.current === location.key) return
    key.current = location.key
    if (type === 'PUSH') setDepth((d) => d + 1)
    else if (type === 'POP') setDepth((d) => Math.max(0, d - 1))
  }, [location.key, type])
  useEffect(() => keepSideUrl(url), [url])
  const [picking, setPicking] = useState(false)

  return (
    <div className="flex h-11 shrink-0 items-center gap-1 border-b border-line px-2">
      <SmallButton icon={ChevronLeft} label="Back" disabled={depth === 0} onClick={() => navigate(-1)} />
      <div className="relative min-w-0">
        <button
          onClick={() => setPicking((p) => !p)}
          aria-expanded={picking}
          className="press flex min-w-0 items-center gap-1 rounded-lg px-2 py-1 text-sm font-medium text-ink hover:bg-raised"
        >
          <span className="truncate">{pageName(url, qc)}</span>
          <ChevronDown size={14} className="shrink-0 text-faint" />
        </button>
        {picking && <PagePicker onPick={(to) => (setPicking(false), navigate(to))} onClose={() => setPicking(false)} />}
      </div>
      <span className="flex-1" />
      <SmallButton
        icon={PanelLeft}
        label="Open as the main page"
        onClick={() => {
          closeBeside()
          onOpenMain(url)
        }}
      />
      <SmallButton icon={X} label="Close the side page" onClick={closeBeside} />
    </div>
  )
}

/** The places the side page can show, as in the sidebar. */
function usePlaces(): { label: string; icon: LucideIcon; to: string }[] {
  const { links } = useModules()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  return [
    { label: 'Home', icon: House, to: '/home' },
    // Pages only: notebooks and other lists of notes don't open beside.
    ...links.flatMap((link) => (link.to && !link.notebook ? [{ label: link.label, icon: link.icon, to: link.to }] : [])),
    ...(caps.data?.ask ? [{ label: 'Ask', icon: Sparkles, to: '/ask' }] : []),
  ]
}

function PagePicker({ onPick, onClose }: { onPick: (to: string) => void; onClose: () => void }) {
  const places = usePlaces()
  useEscape(onClose)
  return (
    <>
      <div className="fixed inset-0 z-30" onClick={onClose} />
      <div className="absolute top-full left-0 z-40 mt-1 max-h-[70vh] w-56 origin-top-left animate-pop overflow-y-auto popover p-1">
        {places.map((p) => (
          <button
            key={p.label}
            onClick={() => onPick(p.to)}
            className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm text-ink hover:bg-raised"
          >
            <p.icon size={15} className="shrink-0 text-muted" />
            <span className="truncate">{p.label}</span>
          </button>
        ))}
      </div>
    </>
  )
}

function SmallButton({ icon: Icon, label, onClick, disabled }: { icon: LucideIcon; label: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      title={label}
      aria-label={label}
      className="press grid size-8 shrink-0 place-items-center rounded-full text-muted transition hover:bg-raised hover:text-ink disabled:opacity-30 disabled:hover:bg-transparent"
    >
      <Icon size={16} />
    </button>
  )
}

