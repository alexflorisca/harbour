import clsx from 'clsx'
import { ArrowDown, Loader2 } from 'lucide-react'
import { PULL_THRESHOLD } from '../lib/usePullToRefresh'

/** The pull-to-refresh handle: an arrow that turns when letting go will refresh, then a spinner. */
export default function PullIndicator({ pull, dragging, refreshing }: { pull: number; dragging: boolean; refreshing: boolean }) {
  const ready = pull >= PULL_THRESHOLD
  return (
    <div
      aria-hidden={!refreshing}
      style={{ height: pull }}
      className={clsx('flex items-end justify-center overflow-hidden', !dragging && 'transition-[height]')}
    >
      <span
        style={{ opacity: Math.min(1, pull / PULL_THRESHOLD) }}
        className="mb-3 grid size-9 place-items-center rounded-full border border-line bg-panel text-accent shadow-card"
      >
        {refreshing ? (
          <Loader2 size={18} className="animate-spin" aria-label="Refreshing" />
        ) : (
          <ArrowDown size={18} className={clsx('transition-transform duration-300 ease-spring', ready && 'rotate-180')} />
        )}
      </span>
    </div>
  )
}
