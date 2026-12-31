import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useLocation } from 'react-router-dom'
import Rail from '../components/Rail'
import type { Adds } from '../lib/adds'
import { setSidebarMode, useSidebarMode } from '../lib/sidebarMode'
import { Slide } from './Slide'

/** Whether the sidebar is sliding out over the page, while the mouse is on its icons. */
function usePeek() {
  const [peek, setPeek] = useState(false)
  const timer = useRef<number>(undefined)
  const cancel = () => window.clearTimeout(timer.current)
  const peekLater = (open: boolean) => {
    cancel()
    // A short wait either way, so the mouse passing over the icons on its way somewhere doesn't open it.
    timer.current = window.setTimeout(() => setPeek(open), open ? 180 : 280)
  }
  useEffect(() => () => window.clearTimeout(timer.current), [])
  // Somewhere new was picked from it: put it away.
  const { pathname, search } = useLocation()
  const here = pathname + search
  const [peekedAt, setPeekedAt] = useState(here)
  if (peekedAt !== here) {
    setPeekedAt(here)
    setPeek(false)
  }
  return { peek, peekLater, cancel }
}

interface Props {
  sidebar: ReactNode
  adds: Adds
  onSearch: () => void
}

/** On desktop the sidebar is expanded, shrunk to its icons, or shrunk with the whole sidebar sliding out over the
 *  page while the mouse is on it, as chosen in Settings. */
export function DesktopSidebar({ sidebar, adds, onSearch }: Props) {
  const mode = useSidebarMode()
  const railed = mode !== 'expanded'
  const peekable = mode === 'hover'
  const { peek, peekLater, cancel } = usePeek()
  return (
    <div
      className="relative flex shrink-0"
      onMouseEnter={peekable ? () => peekLater(true) : undefined}
      onMouseLeave={peekable ? () => peekLater(false) : undefined}
      // A click on the icons acts on them; it shouldn't also open the sidebar a moment later.
      onClickCapture={peekable ? cancel : undefined}
    >
      <Slide width={railed ? 'w-14' : 'w-60'} hidden={false}>
        {railed ? <Rail onExpand={() => setSidebarMode('expanded')} adds={adds} onSearch={onSearch} /> : sidebar}
      </Slide>
      {/* Mounted only while out, so the page never holds a second, hidden copy of the sidebar. */}
      {peekable && peek && <div className="absolute inset-y-0 left-0 z-30 flex w-60 animate-peek shadow-float">{sidebar}</div>}
    </div>
  )
}
