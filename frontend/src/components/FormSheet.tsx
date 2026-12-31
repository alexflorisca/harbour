import { useState, type ReactNode } from 'react'
import Sheet from './Sheet'

/**
 * A sheet to fill in: what it's for at the top, Cancel and the action at the bottom. Making and changing something both
 * open one, so the page beneath stays where it was.
 */
export default function FormSheet({
  title,
  action,
  onSubmit,
  onClose,
  ready = true,
  changed,
  remove,
  children,
}: {
  title: string
  /** What the button does: "Add trip", or "Save" when it changes one. */
  action: string
  /** Saves it. Until that is done it can't be asked for again, so two quick taps don't add two. */
  onSubmit: () => unknown
  onClose: () => void
  /** Whether there is enough to go on. */
  ready?: boolean
  /** Whether closing would lose something. */
  changed?: boolean
  /** The way to be rid of the thing itself, at the far end from the other two. */
  remove?: { label: string; run: () => unknown; danger?: boolean }
  children: ReactNode
}) {
  const [busy, setBusy] = useState(false)
  const run = async (does: () => unknown) => {
    if (busy) return
    setBusy(true)
    try {
      await does()
    } finally {
      setBusy(false)
    }
  }

  return (
    <Sheet
      label={title}
      onClose={onClose}
      swipeToClose={!changed && !busy}
      onSubmit={(e) => {
        e.preventDefault()
        if (ready) void run(onSubmit)
      }}
    >
      <h2 className="section-title">{title}</h2>
      <div data-no-mentions className="-mx-5 mt-3 min-h-0 space-y-3 overflow-y-auto px-5 py-1">
        {children}
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        {remove && (
          <button
            type="button"
            disabled={busy}
            onClick={() => void run(remove.run)}
            className={remove.danger ? 'btn-text -ml-4 text-danger hover:bg-danger-soft hover:text-danger' : 'btn-text -ml-4'}
          >
            {remove.label}
          </button>
        )}
        {/* These two stay side by side, however large the text. */}
        <div className="ml-auto flex gap-2">
          <button type="button" onClick={onClose} className="btn-text">
            Cancel
          </button>
          <button disabled={!ready || busy} className="btn-primary">
            {action}
          </button>
        </div>
      </div>
    </Sheet>
  )
}

/** A box in a form, under its name. */
export function Labelled({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <label className="block min-w-0">
      <span className="mb-1 block text-xs text-muted">{label}</span>
      {children}
    </label>
  )
}
