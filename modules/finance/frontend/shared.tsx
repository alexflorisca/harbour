import clsx from 'clsx'
import type { ReactNode } from 'react'
import type { Category } from './api'

import SheetHeader from '@/components/SheetHeader'
import Sheet from '@/components/Sheet'
import { row } from '@/lib/rows'

/** A titled card on the Money page. */
export { default as Section } from '@/components/Card'
export { Sheet }

export function QuietButton({ onClick, children, className }: { onClick: () => void; children: ReactNode; className?: string }) {
  return (
    <button onClick={onClick} className={clsx('btn-text btn-small', className)}>
      {children}
    </button>
  )
}

/** Picks a category for a transaction. */
export function CategorySheet({
  categories,
  current,
  title,
  onPick,
  onClose,
}: {
  categories: Category[]
  current: string
  title: string
  onPick: (key: string) => void
  onClose: () => void
}) {
  return (
    <Sheet label="Category" onClose={onClose}>
      <SheetHeader title={title} onClose={onClose} />
      <p className="mt-0.5 text-xs text-muted">Others from the same place move too.</p>
      <div className="mt-4 flex flex-wrap gap-2 overflow-y-auto">
        {categories.map((c) => (
          <button key={c.key} {...row()} onClick={() => onPick(c.key)} aria-pressed={c.key === current} className="pill">
            {c.label}
          </button>
        ))}
      </div>
    </Sheet>
  )
}
