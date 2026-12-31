import clsx from 'clsx'

const WIDTHS = [72, 56, 64, 48, 60]

/** Soft rows that pulse in turn while a list loads, in place of a spinner. */
export function PlaceholderRows({ rows = 3, lines = 2, className }: { rows?: number; lines?: 1 | 2 | 3; className?: string }) {
  return (
    <div role="status" aria-label="Loading">
      <ul aria-hidden className={clsx('space-y-1', className)}>
        {WIDTHS.slice(0, rows).map((w, i) => (
          <li key={i} className="animate-pulse space-y-2 py-3" style={{ animationDelay: `${i * 120}ms` }}>
            <div className="h-3.5 rounded-full bg-raised" style={{ width: `${w}%` }} />
            {lines > 1 && <div className="h-3 w-full rounded-full bg-raised/70" />}
            {lines > 2 && <div className="h-3 w-2/3 rounded-full bg-raised/70" />}
          </li>
        ))}
      </ul>
    </div>
  )
}
