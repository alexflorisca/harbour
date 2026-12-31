import clsx from 'clsx'
import { Check } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { menuOpened } from '../lib/openMenu'

/** Chrome's own way for Back to close something small, where there is one. */
type Watcher = { onclose: (() => void) | null; destroy: () => void }
const CloseWatcher = (globalThis as { CloseWatcher?: new () => Watcher }).CloseWatcher

const GAP = 6
const EDGE = 8

/**
 * A small menu that opens by `anchor`, above it where there's no room below, over whatever it's in, so a short sheet
 * can't cut it off, or at `point` for a menu that opens where something was right-clicked. Fill it with `PopMenuItem`s. Arrow keys move through it, and Esc closes only the menu.
 */
export default function PopMenu({
  label,
  heading,
  anchor,
  point,
  width = 'w-56',
  onClose,
  children,
}: {
  label: string
  /** Shows the label at the top, for a menu whose button doesn't say what is being chosen. */
  heading?: boolean
  anchor: HTMLElement
  point?: { x: number; y: number }
  width?: string
  onClose: () => void
  children: ReactNode
}) {
  const [at, setAt] = useState<{ top: number; left: number } | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const { x, y } = point ?? {}

  useLayoutEffect(() => {
    if (!box.current) return
    const r = x === undefined || y === undefined ? anchor.getBoundingClientRect() : new DOMRect(x, y)
    const { offsetWidth: width, offsetHeight: height } = box.current
    const below = r.bottom + GAP
    setAt({
      top: below + height > window.innerHeight - EDGE ? Math.max(EDGE, r.top - height - GAP) : below,
      // Lined up with whichever end of the anchor it's nearer to.
      left: Math.max(
        EDGE,
        Math.min(r.left + r.width / 2 > window.innerWidth / 2 ? r.right - width : r.left, window.innerWidth - width - EDGE),
      ),
    })
  }, [anchor, x, y])
  const placed = !!at
  useEffect(() => {
    if (!placed) return
    const menu = box.current
    const chosen = menu?.querySelector<HTMLElement>('[aria-checked="true"]')
    // In a list long enough to scroll, what's chosen starts in the middle.
    if (menu && chosen) menu.scrollTop = chosen.offsetTop - (menu.clientHeight - chosen.offsetHeight) / 2
    ;(chosen ?? menu?.querySelector<HTMLElement>('button, input'))?.focus({ preventScroll: true })
  }, [placed])

  useEffect(() => {
    const shown = menuOpened(onClose)
    const back = CloseWatcher && new CloseWatcher()
    if (back) back.onclose = onClose
    return () => {
      back?.destroy()
      shown()
    }
  }, [onClose])

  // Caught before the sheet or window behind hears them, which Escape would close.
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLInputElement
      if (!typing && e.key.length === 1 && e.key !== ' ' && !e.ctrlKey && !e.metaKey && !e.altKey) {
        // A letter goes to the next choice that starts with it.
        e.stopPropagation()
        const items = [...(box.current?.querySelectorAll<HTMLElement>('button') ?? [])]
        const at = items.indexOf(document.activeElement as HTMLElement)
        const from = [...items.slice(at + 1), ...items.slice(0, at + 1)]
        from.find((i) => i.textContent?.trim().toLowerCase().startsWith(e.key.toLowerCase()))?.focus()
        return
      }
      if (!['Escape', 'ArrowDown', 'ArrowUp', 'Tab'].includes(e.key)) return
      e.stopPropagation()
      e.preventDefault()
      if (e.key === 'Escape') {
        onClose()
        return anchor.focus()
      }
      const items = [...(box.current?.querySelectorAll<HTMLElement>('button') ?? [])]
      const step = e.key === 'ArrowUp' || (e.key === 'Tab' && e.shiftKey) ? -1 : 1
      items.at((items.indexOf(document.activeElement as HTMLElement) + step) % items.length)?.focus()
    }
    window.addEventListener('keydown', key, true)
    return () => window.removeEventListener('keydown', key, true)
  }, [anchor, onClose])

  return createPortal(
    // Taps stay in the menu: React would pass them on to the sheet or row it was opened from.
    <div onClick={(e) => e.stopPropagation()} onMouseDown={(e) => e.stopPropagation()}>
      <div className="fixed inset-0 z-[69]" onClick={onClose} />
      <div
        ref={box}
        role="menu"
        aria-label={label}
        style={{ top: at ? `max(${at.top}px, env(safe-area-inset-top))` : 0, left: at?.left ?? 0, visibility: at ? undefined : 'hidden' }}
        className={clsx(
          'popover fixed z-[70] max-h-[min(24rem,calc(100dvh-1rem))] max-w-[calc(100vw-1rem)] animate-pop overflow-y-auto p-1 text-sm text-ink',
          width,
        )}
      >
        {heading && <p className="px-2.5 pt-1.5 pb-1 text-xs text-muted">{label}</p>}
        {children}
      </div>
    </div>,
    document.body,
  )
}

export function PopMenuItem({
  icon,
  end,
  danger,
  checked,
  onClick,
  children,
}: {
  icon?: ReactNode
  /** Something small at the end of the row: a date. */
  end?: ReactNode
  danger?: boolean
  /** For a menu that picks one of several: the one it is now has a tick. */
  checked?: boolean
  onClick: () => void
  children: ReactNode
}) {
  return (
    <button
      type="button"
      role={checked === undefined ? 'menuitem' : 'menuitemradio'}
      aria-checked={checked}
      onClick={onClick}
      className={clsx(
        'flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2.5 text-left transition md:py-1.5',
        danger ? 'text-danger hover:bg-danger-soft' : 'hover:bg-raised',
      )}
    >
      {icon && <span className="shrink-0 text-muted">{icon}</span>}
      <span className="min-w-0 flex-1">{children}</span>
      {end}
      {checked && <Check size={15} className="shrink-0 text-accent" />}
    </button>
  )
}
