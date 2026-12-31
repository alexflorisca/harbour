import clsx from 'clsx'
import { addDays, addMonths, format, isValid, parseISO, startOfMonth, startOfWeek } from 'date-fns'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

const iso = (d: Date) => format(d, 'yyyy-MM-dd')
const WIDTH = 304

/**
 * A month of days to pick from, laid out like the Calendar's month view (Monday first, rounded day tiles, today
 * outlined, the chosen day in the accent) and drawn in the app's theme, unlike the browser's own date picker.
 * Opens under `anchor`, kept on screen; Esc or a click outside closes it.
 */
export default function DatePicker({
  anchor,
  value,
  onPick,
  onClose,
  clearLabel,
}: {
  anchor: HTMLElement | null
  /** ISO date, or '' for none. */
  value: string
  onPick: (iso: string) => void
  onClose: () => void
  /** Shown as a button that picks '' when given. */
  clearLabel?: string
}) {
  const chosen = value && isValid(parseISO(value)) ? parseISO(value) : null
  const today = iso(new Date())
  const [month, setMonth] = useState(() => startOfMonth(chosen ?? new Date()))
  const [at, setAt] = useState<{ top: number; left: number } | null>(null)
  const box = useRef<HTMLDivElement>(null)

  useLayoutEffect(() => {
    if (!anchor) return
    const r = anchor.getBoundingClientRect()
    const height = box.current?.offsetHeight ?? 380
    const below = r.bottom + 8
    const top = below + height > window.innerHeight - 8 ? Math.max(8, r.top - height - 8) : below
    const left = Math.min(Math.max(8, r.left), window.innerWidth - WIDTH - 8)
    setAt({ top, left })
  }, [anchor])

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        onClose()
      }
    }
    const down = (e: PointerEvent) => {
      const t = e.target as Node
      if (!box.current?.contains(t) && !anchor?.contains(t)) onClose()
    }
    window.addEventListener('keydown', key, true)
    window.addEventListener('pointerdown', down, true)
    return () => {
      window.removeEventListener('keydown', key, true)
      window.removeEventListener('pointerdown', down, true)
    }
  }, [anchor, onClose])

  const first = startOfWeek(month, { weekStartsOn: 1 })
  const pick = (d: string) => {
    onPick(d)
    onClose()
  }

  return createPortal(
    // Taps stay in the picker: React would pass them on to the row or sheet it was opened from.
    <div
      ref={box}
      onClick={(e) => e.stopPropagation()}
      onMouseDown={(e) => e.stopPropagation()}
      onTouchStart={(e) => e.stopPropagation()}
      role="dialog"
      aria-label="Choose a date"
      style={{ top: at?.top ?? -9999, left: at?.left ?? 0, width: WIDTH }}
      className="fixed z-[70] origin-top-left animate-pop popover p-3"
    >
      <div className="mb-2 flex items-center gap-1">
        <span className="flex-1 pl-1 font-semibold">{format(month, 'MMMM yyyy')}</span>
        <button
          type="button"
          onClick={() => setMonth((m) => addMonths(m, -1))}
          aria-label="Previous month"
          className="press grid size-9 place-items-center rounded-full text-muted hover:bg-raised hover:text-ink"
        >
          <ChevronLeft size={18} />
        </button>
        <button
          type="button"
          onClick={() => setMonth((m) => addMonths(m, 1))}
          aria-label="Next month"
          className="press grid size-9 place-items-center rounded-full text-muted hover:bg-raised hover:text-ink"
        >
          <ChevronRight size={18} />
        </button>
      </div>
      <div role="grid" className="grid grid-cols-7 gap-1">
        {['M', 'T', 'W', 'T', 'F', 'S', 'S'].map((l, n) => (
          <span key={n} aria-hidden className="pb-1 text-center text-2xs font-medium text-faint">
            {l}
          </span>
        ))}
        {Array.from({ length: 42 }, (_, n) => {
          const date = addDays(first, n)
          const key = iso(date)
          const inMonth = date.getMonth() === month.getMonth()
          const selected = chosen && key === iso(chosen)
          return (
            <button
              key={key}
              type="button"
              role="gridcell"
              aria-selected={!!selected}
              aria-label={format(date, 'EEEE d MMMM yyyy')}
              onClick={() => pick(key)}
              className={clsx(
                'press grid aspect-square place-items-center rounded-xl text-sm tabular-nums transition',
                selected
                  ? 'bg-accent font-semibold text-white'
                  : inMonth
                    ? 'bg-raised/70 text-ink hover:bg-accent-soft'
                    : 'text-faint hover:bg-raised',
                key === today && !selected && 'font-bold outline-1 -outline-offset-4 outline-current',
              )}
            >
              {date.getDate()}
            </button>
          )
        })}
      </div>
      <div className="mt-3 flex items-center gap-2 text-sm">
        <button type="button" onClick={() => pick(today)} className="press rounded-full bg-raised px-3 py-1.5 text-muted hover:text-ink">
          Today
        </button>
        <span className="flex-1" />
        {clearLabel && value && (
          <button
            type="button"
            onClick={() => pick('')}
            className="press rounded-full px-3 py-1.5 text-muted hover:bg-raised hover:text-ink"
          >
            {clearLabel}
          </button>
        )}
      </div>
    </div>,
    document.body,
  )
}
