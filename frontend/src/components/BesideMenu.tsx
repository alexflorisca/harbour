import { Columns2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { markBeside, wantsBeside } from '../lib/split'
import { useIsMobile } from '../lib/useIsMobile'

/**
 * Side by side from a list of places (the sidebar, the rail): Shift-click a place, or right-click it and pick
 * "Open side by side". Places are the buttons marked `data-nav`. Spread `handlers` on the list and render `menu`.
 */
export function useBesideMenu() {
  const mobile = useIsMobile()
  const [at, setAt] = useState<{ x: number; y: number; target: HTMLElement } | null>(null)
  useEffect(() => {
    if (!at) return
    const close = () => setAt(null)
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && close()
    window.addEventListener('keydown', onKey)
    window.addEventListener('resize', close)
    window.addEventListener('scroll', close, true)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('resize', close)
      window.removeEventListener('scroll', close, true)
    }
  }, [at])

  const handlers = {
    onClickCapture: (e: React.MouseEvent) => {
      if (wantsBeside(e, mobile) && (e.target as HTMLElement).closest('[data-nav]')) markBeside()
    },
    onContextMenu: (e: React.MouseEvent) => {
      const target = !mobile && (e.target as HTMLElement).closest<HTMLElement>('[data-nav]')
      if (!target) return
      e.preventDefault()
      setAt({ x: e.clientX, y: e.clientY, target })
    },
  }

  const menu = at && (
    <>
      <div className="fixed inset-0 z-50" onClick={() => setAt(null)} onContextMenu={(e) => (e.preventDefault(), setAt(null))} />
      <div
        role="menu"
        style={{ left: Math.min(at.x, window.innerWidth - 230), top: Math.min(at.y, window.innerHeight - 60) }}
        className="fixed z-50 w-56 origin-top-left animate-pop popover p-1"
      >
        <button
          role="menuitem"
          autoFocus
          onClick={() => {
            const target = at.target
            setAt(null)
            markBeside()
            target.click()
          }}
          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm text-ink hover:bg-raised"
        >
          <Columns2 size={15} className="shrink-0 text-muted" />
          <span className="flex-1">Open side by side</span>
          <kbd className="font-sans text-2xs text-faint">⇧ click</kbd>
        </button>
      </div>
    </>
  )

  return { handlers, menu }
}
