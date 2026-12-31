import clsx from 'clsx'
import { LayoutGrid, List } from 'lucide-react'
import { useLayout, type Layout, type LayoutScope } from '../lib/layout'

/** A header button that switches a page between rows and icons (tiles). */
export default function ViewToggle({ scope, fallback, className }: { scope: LayoutScope; fallback?: Layout; className?: string }) {
  const [layout, setLayout] = useLayout(scope, fallback)
  const grid = layout === 'grid'
  const label = grid ? 'Show as a list' : 'Show as icons'
  return (
    <button
      onClick={() => setLayout(grid ? 'list' : 'grid')}
      title={label}
      aria-label={label}
      className={clsx(
        'press tap grid size-8 place-items-center rounded-full text-muted transition hover:bg-raised hover:text-ink',
        className,
      )}
    >
      {grid ? <List className="size-5 md:size-4" /> : <LayoutGrid className="size-5 md:size-4" />}
    </button>
  )
}
