import clsx from 'clsx'
import { Check } from 'lucide-react'
import { useState } from 'react'
import type { CalendarEvent } from '@/api'
import Sheet from '@/components/Sheet'
import { plural } from '@/lib/format'
import type { Scope } from './api'

const LABELS: Record<Scope, string> = { this: 'Just this one', following: 'This and later ones', all: 'All of them' }

/** Whether a change to an event has anything to ask first: which of a series it's for, or whether to email guests. */
export const asks = (e: CalendarEvent) => !!e.repeats || !!e.guests

/**
 * Asks about a change to an event before it is made: which ones, when it repeats, and whether its guests get an email.
 */
export default function Confirm({
  event: e,
  title,
  body,
  action,
  danger,
  scopes = ['this', 'following', 'all'],
  tells = !!e.guests,
  onClose,
  onConfirm,
}: {
  event: CalendarEvent
  title: string
  body?: string
  action: string
  danger?: boolean
  /** The choices offered for an event that repeats. */
  scopes?: Scope[]
  /** Whether there is anyone to email. */
  tells?: boolean
  onClose: () => void
  /** Resolves once it's done, whether or not it worked. */
  onConfirm: (scope: Scope, tell: boolean) => Promise<unknown>
}) {
  const [scope, setScope] = useState<Scope>(scopes[0])
  const [tell, setTell] = useState(true)
  const [busy, setBusy] = useState(false)

  return (
    <Sheet
      label={title}
      onClose={busy ? () => {} : onClose}
      swipeToClose={!busy}
      onSubmit={async (ev) => {
        ev.preventDefault()
        if (busy) return
        setBusy(true)
        await onConfirm(e.repeats ? scope : 'this', tells && tell)
        setBusy(false)
      }}
    >
      <h2 className="section-title text-balance">{title}</h2>
      {body && <p className="mt-1.5 text-sm text-muted">{body}</p>}
      {e.repeats && scopes.length > 1 && (
        <div role="radiogroup" aria-label="Which ones" className="mt-4 space-y-1.5">
          {scopes.map((s) => (
            <button
              key={s}
              type="button"
              role="radio"
              aria-checked={scope === s}
              onClick={() => setScope(s)}
              className={clsx(
                'flex w-full items-center justify-between rounded-xl border px-3.5 py-2.5 text-left text-sm transition',
                scope === s ? 'border-accent bg-accent-soft font-medium text-accent' : 'border-line hover:bg-raised',
              )}
            >
              {LABELS[s]}
              {scope === s && <Check size={15} strokeWidth={2.5} className="animate-tick" />}
            </button>
          ))}
        </div>
      )}
      {tells && (
        <label className="mt-4 flex items-center gap-2.5 text-sm">
          <input type="checkbox" checked={tell} onChange={(ev) => setTell(ev.target.checked)} className="size-4" />
          {e.guests ? `Email the ${e.guests === 1 ? 'guest' : plural(e.guests, 'guest')} about it` : 'Email the guests about it'}
        </label>
      )}
      <div className="mt-5 flex gap-2">
        <button type="button" onClick={onClose} disabled={busy} className="btn-outline flex-1">
          Cancel
        </button>
        <button type="submit" disabled={busy} className={clsx('flex-1', danger ? 'btn-danger' : 'btn-primary')}>
          {action}
        </button>
      </div>
    </Sheet>
  )
}
