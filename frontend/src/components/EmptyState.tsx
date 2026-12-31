import clsx from 'clsx'
import type { ReactNode } from 'react'
import { Scene, type SceneName } from './Scene'

/** What goes here and how to start: a small scene (or an icon in a tile where a picture would be too much), one bold line, one muted line and at most one action. */
export function EmptyState({
  icon,
  scene,
  title,
  children,
  action,
  className,
}: {
  icon?: ReactNode
  scene?: SceneName
  title: string
  children?: ReactNode
  action?: ReactNode
  className?: string
}) {
  return (
    <div
      className={clsx(
        'flex animate-enter flex-col items-center px-6 text-center',
        className ?? (scene ? 'pt-[7vh] pb-10' : 'pt-[12vh] pb-10'),
      )}
    >
      {scene ? (
        <Scene name={scene} />
      ) : (
        <span className="grid size-12 place-items-center rounded-2xl bg-accent-soft text-accent">{icon}</span>
      )}
      <h2 className="mt-4 text-base font-semibold text-balance text-ink">{title}</h2>
      {children && <div className="mt-1 max-w-xs text-sm text-pretty text-muted">{children}</div>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

/** A search that found nothing: quieter than an empty state, with no tile. */
export function NoMatches({ q, className }: { q: string; className?: string }) {
  return <p className={clsx('px-4 text-center text-sm text-muted', className ?? 'py-10')}>Nothing matches “{q.trim()}”</p>
}
