import clsx from 'clsx'
import { differenceInCalendarDays, format } from 'date-fns'
import { CalendarClock, X } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import DatePicker from '../DatePicker'
import { howLong, when } from './draft'

/** A date that matters later, with how long is left. Clicking it opens the date picker. */
export function DateCard({
  icon,
  label,
  iso,
  empty,
  onChange,
  children,
}: {
  icon: ReactNode
  label: string
  iso: string
  empty: string
  onChange: (iso: string) => void
  children?: ReactNode
}) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const d = when(iso)
  const left = d ? differenceInCalendarDays(d, new Date()) : null
  return (
    <div
      className={clsx(
        'rounded-2xl border p-3',
        left !== null && left >= 0 && left <= 7 ? 'border-accent/40 bg-accent-soft/50' : 'border-line',
      )}
    >
      <div className="relative">
        <button onClick={(e) => setAnchor(anchor ? null : e.currentTarget)} className="block w-full text-left">
          <div className="flex items-center gap-1.5 text-xs text-faint">
            {icon} {label}
          </div>
          {d ? (
            <>
              <div className="mt-1 font-semibold">{format(d, 'd MMM yyyy')}</div>
              <div className={clsx('mt-0.5 flex items-center gap-1 text-xs', left! < 0 ? 'text-faint' : 'text-muted')}>
                <CalendarClock size={11} /> {howLong(iso)}
              </div>
            </>
          ) : (
            <div className="mt-1 text-sm text-faint">{empty}</div>
          )}
        </button>
        {anchor && <DatePicker anchor={anchor} value={d ? iso : ''} onPick={onChange} onClose={() => setAnchor(null)} clearLabel="Clear" />}
        {d && (
          <button
            onClick={() => onChange('')}
            aria-label={`Clear ${label.toLowerCase()}`}
            title="Clear"
            className="tap absolute top-0 right-0 grid size-6 place-items-center rounded-full text-faint hover:bg-raised hover:text-ink"
          >
            <X size={13} />
          </button>
        )}
      </div>
      {children}
    </div>
  )
}
