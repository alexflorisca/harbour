import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { Check } from 'lucide-react'
import { type ReactNode } from 'react'
import { api } from '../api'
import { splitQuantity } from '../recipe'
import { withConversions } from '../units'

/** A line with each measure in the other system followed by what it is in the person's own, and optionally the leading amount
 *  in bold so it can be found at a glance. */
export function Measured({ line, boldAmount }: { line: string; boldAmount?: boolean }) {
  const units = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false }).data?.units ?? 'metric'
  return (
    <>
      {withConversions(line, units).map((seg, i) => {
        if (seg.added) {
          return (
            <span key={i} className="text-[0.85em] whitespace-nowrap text-muted">
              {seg.text}
            </span>
          )
        }
        if (boldAmount && i === 0) {
          const [qty, rest] = splitQuantity(seg.text)
          return (
            <span key={i}>
              {qty && <strong className="font-semibold">{qty}</strong>}
              {rest}
            </span>
          )
        }
        return <span key={i}>{seg.text}</span>
      })}
    </>
  )
}

export function SectionTitle({ children, className }: { children: ReactNode; className?: string }) {
  const margin = /\bmb-/.test(className ?? '') ? '' : 'mb-2'
  return <h2 className={clsx(margin, 'text-[1.15em] font-bold tracking-tight', className)}>{children}</h2>
}

export function GroupTitle({ children }: { children: ReactNode }) {
  return <h3 className="mt-4 mb-1 text-[0.9em] font-semibold">{children}</h3>
}

export function Tick({ on }: { on: boolean }) {
  return (
    <span
      className={clsx(
        'mt-[0.1em] grid size-[1.3em] shrink-0 place-items-center rounded-full border-2 transition',
        on ? 'scale-105 border-accent bg-accent text-white' : 'border-faint/60',
      )}
    >
      {on && <Check size={13} strokeWidth={3} className="animate-tick" />}
    </span>
  )
}

export function IconButton({
  label,
  onClick,
  disabled,
  children,
}: {
  label: string
  onClick: () => void
  disabled?: boolean
  children: ReactNode
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      aria-label={label}
      title={label}
      className="grid size-10 place-items-center rounded-full text-muted hover:text-ink active:bg-raised disabled:opacity-30"
    >
      {children}
    </button>
  )
}
