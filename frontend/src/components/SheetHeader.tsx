import clsx from 'clsx'
import { X } from 'lucide-react'
import type { ReactNode } from 'react'

/** The round X at the top right of every sheet and dialog. */
export function CloseButton({ onClick, className }: { onClick: () => void; className?: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label="Close"
      title="Close (Esc)"
      className={clsx(
        'press -my-2 -mr-2 grid size-10 shrink-0 place-items-center rounded-full text-muted transition hover:bg-raised hover:text-ink md:-my-1 md:-mr-1.5 md:size-8',
        className,
      )}
    >
      <X className="size-5 md:size-4" />
    </button>
  )
}

/**
 * The top of every sheet: what it is, quiet icon buttons for it, then the X.
 * `before` stands to the left of the title (a picture, a task's tick) and `detail` under it.
 */
export default function SheetHeader({
  title,
  detail,
  before,
  actions,
  onClose,
  className,
}: {
  title: ReactNode
  detail?: ReactNode
  before?: ReactNode
  /** `ToolButton`s, and `MoreMenu` last. */
  actions?: ReactNode
  onClose: () => void
  className?: string
}) {
  return (
    <div className={clsx('flex shrink-0 items-start gap-3', className)}>
      {before}
      <div className="min-w-0 flex-1">
        {typeof title === 'string' ? <h2 className="section-title wrap-anywhere">{title}</h2> : title}
        {detail && <div className="mt-0.5 text-sm text-muted">{detail}</div>}
      </div>
      <div className="-my-1.5 -mr-2 flex shrink-0 items-center md:-my-0.5 md:-mr-1.5">
        {actions}
        <CloseButton onClick={onClose} className="m-0 md:m-0" />
      </div>
    </div>
  )
}
