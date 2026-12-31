// How the desktop sidebar shows on every page, chosen per device.
import { useEffect, useState } from 'react'

/** expanded: the whole sidebar stays. collapsed: icons only. hover: icons only, the whole sidebar shows on mouse over. */
export type SidebarMode = 'expanded' | 'collapsed' | 'hover'

const KEY = 'sidebar'
/** The collapsed kind to go back to after the sidebar was expanded from its icons. */
const LAST_COLLAPSED = 'sidebar-collapsed'
const EVENT = 'sidebarmodechange'

export function sidebarMode(): SidebarMode {
  const v = localStorage.getItem(KEY)
  // 'open' and 'auto' are what the older two-way switch stored.
  if (v === 'expanded' || v === 'open') return 'expanded'
  if (v === 'collapsed') return 'collapsed'
  return 'hover'
}

export function setSidebarMode(mode: SidebarMode) {
  if (mode !== 'expanded') localStorage.setItem(LAST_COLLAPSED, mode)
  localStorage.setItem(KEY, mode)
  window.dispatchEvent(new Event(EVENT))
}

/** Back from expanded to whichever collapsed kind was used last. */
export function collapseSidebar() {
  setSidebarMode(localStorage.getItem(LAST_COLLAPSED) === 'collapsed' ? 'collapsed' : 'hover')
}

export function useSidebarMode(): SidebarMode {
  const [mode, setMode] = useState(sidebarMode)
  useEffect(() => {
    const sync = () => setMode(sidebarMode())
    window.addEventListener(EVENT, sync)
    window.addEventListener('storage', sync)
    return () => {
      window.removeEventListener(EVENT, sync)
      window.removeEventListener('storage', sync)
    }
  }, [])
  return mode
}
