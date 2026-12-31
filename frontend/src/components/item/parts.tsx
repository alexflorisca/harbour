// Small pieces the note view and its sections share.

import clsx from 'clsx'
import { ArrowLeft, ChevronRight, X } from 'lucide-react'
import { useState } from 'react'

export function RemoveButton({ onClick }: { onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      title="Remove"
      aria-label="Remove"
      className="absolute top-1/2 right-1.5 -translate-y-1/2 rounded-lg p-2 text-faint transition hover:bg-raised hover:text-ink md:p-1.5 on-hover"
    >
      <X size={14} />
    </button>
  )
}

export function Collapsible({ title, defaultOpen = false, children }: { title: string; defaultOpen?: boolean; children: React.ReactNode }) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div className="mt-3 rounded-xl border border-line">
      <button onClick={() => setOpen(!open)} className="flex w-full items-center gap-1.5 px-4 py-2.5 text-sm font-medium">
        <ChevronRight size={15} className={clsx('text-faint transition', open && 'rotate-90')} />
        {title}
      </button>
      {open && <div className="max-h-[60vh] overflow-y-auto border-t border-line px-4 py-3">{children}</div>}
    </div>
  )
}

export function Banner({ icon, tone, children }: { icon: React.ReactNode; tone?: 'error'; children: React.ReactNode }) {
  return (
    <div
      className={clsx(
        'mt-5 flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm',
        tone === 'error' ? 'bg-danger-soft text-danger' : 'bg-raised text-muted',
      )}
    >
      {icon}
      {children}
    </div>
  )
}

export function ToolButton({
  icon,
  label,
  onClick,
  danger,
}: {
  icon: React.ReactNode
  label: string
  onClick: () => void
  danger?: boolean
}) {
  return (
    <button
      title={label}
      aria-label={label}
      onClick={onClick}
      className={clsx(
        'rounded-lg p-2.5 transition md:rounded-lg md:p-1.5 [&_svg]:size-[19px] md:[&_svg]:size-[15px]',
        danger ? 'text-danger hover:bg-danger-soft' : 'text-muted hover:bg-raised hover:text-ink',
      )}
    >
      {icon}
    </button>
  )
}

/** Back to the list, on phones, where an open note covers it. */
export function BackButton({ onClick }: { onClick: () => void }) {
  return (
    <button onClick={onClick} aria-label="Back" className="rounded-lg p-2.5 text-ink active:bg-raised md:hidden">
      <ArrowLeft size={20} />
    </button>
  )
}
