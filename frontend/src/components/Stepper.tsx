import { Minus, Plus } from 'lucide-react'
import type { ReactNode } from 'react'

const BUTTON =
  'press tap grid size-8 shrink-0 place-items-center rounded-full border border-line text-ink transition hover:bg-raised disabled:opacity-30 md:size-6 [&_svg]:size-3.5 md:[&_svg]:size-3'

/** A small number changed one step at a time, with what it says between its − and +. */
export default function Stepper({
  of,
  onStep,
  least,
  most,
  children,
}: {
  /** What it counts, as "days" for "Fewer days" and "More days". */
  of: string
  onStep: (by: 1 | -1) => void
  /** It can't go lower, or higher. */
  least?: boolean
  most?: boolean
  children: ReactNode
}) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <button type="button" aria-label={`Fewer ${of}`} disabled={least} onClick={() => onStep(-1)} className={BUTTON}>
        <Minus />
      </button>
      {children}
      <button type="button" aria-label={`More ${of}`} disabled={most} onClick={() => onStep(1)} className={BUTTON}>
        <Plus />
      </button>
    </span>
  )
}
