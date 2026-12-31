import clsx from 'clsx'
import type { ReactNode } from 'react'

/**
 * A titled card on a page of cards (Money, Email, Habits, Calendar, Plants): `panel` on `bg`,
 * `radius-2xl`, `shadow-card`, no border. The title is the card title: 16px semibold in `accent`.
 */
export default function Card({
  title,
  hint,
  action,
  children,
  className,
}: {
  title?: ReactNode
  /** One muted line under the title. */
  hint?: ReactNode
  action?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={clsx('animate-enter rounded-2xl bg-panel px-4 py-3.5 shadow-card', className)}>
      {(title || action) && (
        <div className="mb-1 flex min-h-7 items-center gap-2">
          {title && <h2 className="card-title flex-1">{title}</h2>}
          {action}
        </div>
      )}
      {hint && <p className="mb-1 text-xs text-muted">{hint}</p>}
      {children}
    </section>
  )
}
