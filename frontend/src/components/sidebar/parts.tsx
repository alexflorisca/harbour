import clsx from 'clsx'
import { ChevronRight, Hash } from 'lucide-react'
import type { ReactNode } from 'react'
import Collapse from '../Collapse'

export function NavItem({
  icon,
  label,
  count,
  active,
  expanded,
  trailing,
  beside,
  onClick,
}: {
  icon: ReactNode
  label: string
  count?: number
  active?: boolean
  /** For one that opens and closes what's under it. */
  expanded?: boolean
  trailing?: ReactNode
  /** Can open side by side (Shift-click, right-click): notes and pages, never notebooks or other lists. */
  beside?: boolean
  onClick: () => void
}) {
  return (
    <button
      onClick={onClick}
      data-nav={beside ? '' : undefined}
      aria-current={active ? 'page' : undefined}
      aria-expanded={expanded}
      className={clsx(
        'flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-[0.9375rem] transition md:gap-2.5 md:rounded-lg md:py-1.5 md:text-sm',
        active ? 'bg-accent-soft font-medium text-accent' : 'text-muted hover:bg-raised hover:text-ink',
      )}
    >
      <span className="shrink-0">{icon}</span>
      <span className="truncate">{label}</span>
      {count !== undefined && (
        <span key={count} className="ml-auto animate-fade text-xs tabular-nums text-faint">
          {count}
        </span>
      )}
      {trailing && <span className={clsx('shrink-0', count === undefined && 'ml-auto')}>{trailing}</span>}
    </button>
  )
}

export function TagChip({ name, active, onClick }: { name: string; active: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className={clsx(
        'press flex items-center gap-0.5 rounded-lg px-2.5 py-1.5 text-sm md:px-1.5 md:py-0.5 md:text-xs',
        active ? 'bg-accent text-white' : 'bg-raised text-muted hover:text-ink',
      )}
    >
      <Hash size={10} />
      {name}
    </button>
  )
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <div className="mb-1 flex items-center justify-between px-3">
        <h3 className="group-label">{title}</h3>
      </div>
      <div className="space-y-px">{children}</div>
    </div>
  )
}

export function Chevron({ open }: { open: boolean }) {
  return <ChevronRight size={14} className={clsx('text-faint transition-transform duration-300 ease-spring', open && 'rotate-90')} />
}

/** A row that opens to more beneath it. */
export function Folder({
  icon,
  label,
  open,
  onToggle,
  active,
  count,
  className = 'space-y-px pl-4',
  children,
}: {
  icon: ReactNode
  label: string
  open: boolean
  onToggle: () => void
  /** The page being looked at is inside, which the row shows while it's closed. */
  active: boolean
  /** What's waiting inside, shown while it's closed. */
  count?: number
  className?: string
  children: ReactNode
}) {
  return (
    <div>
      <NavItem
        icon={icon}
        label={label}
        expanded={open}
        active={!open && active}
        count={open ? undefined : count}
        trailing={<Chevron open={open} />}
        onClick={onToggle}
      />
      <Collapse open={open} className={className}>
        {children}
      </Collapse>
    </div>
  )
}
