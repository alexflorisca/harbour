import { AlertCircle } from 'lucide-react'
import { useState } from 'react'
import JobsPanel from '../JobsPanel'
import { plural } from '../../lib/format'

/** How much is still being processed, or couldn't be, opening to what it is. */
export function JobsNotice({ pending, failed }: { pending: number; failed: number }) {
  const [open, setOpen] = useState(false)
  if (!pending && !failed) return null
  return (
    <div className="relative">
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center gap-2 rounded-lg px-3 py-1.5 text-left text-xs text-muted hover:bg-raised hover:text-ink"
      >
        {pending > 0 ? (
          <>
            <span aria-hidden className="grid size-3 shrink-0 place-items-center">
              <span className="size-1.5 rounded-full bg-accent" />
            </span>
            Processing {plural(pending, 'item')}…
          </>
        ) : (
          <>
            <AlertCircle size={13} className="text-danger" />
            {plural(failed, 'item')} couldn’t be processed
          </>
        )}
      </button>
      {open && <JobsPanel onClose={() => setOpen(false)} />}
    </div>
  )
}
