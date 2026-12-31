import clsx from 'clsx'
import { Loader2, RefreshCw, Sparkles, X } from 'lucide-react'
import { TextLinks } from '../TextLinks'

/** The item's summary, with buttons to write it again or take it away. */
export default function Summary({
  text,
  writing,
  onUpdate,
  onRemove,
}: {
  text: string
  /** Whether the AI is writing one now. */
  writing: boolean
  /** Left out when there is no AI to ask. */
  onUpdate?: () => void
  /** Left out when the item can't be changed. */
  onRemove?: () => void
}) {
  return (
    <div className="mt-5 rounded-xl border border-accent/20 bg-accent-soft/60 px-4 py-3 text-sm leading-relaxed">
      <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-accent">
        <Sparkles size={12} /> Summary
        {onRemove && text && (
          <span className="ml-auto flex items-center gap-0.5 text-muted">
            {onUpdate && (
              <button
                onClick={onUpdate}
                disabled={writing}
                aria-label="Update the summary"
                title="Update the summary"
                className="tap press rounded p-1 hover:text-accent"
              >
                <RefreshCw size={12} className={clsx(writing && 'animate-spin')} />
              </button>
            )}
            <button
              onClick={onRemove}
              aria-label="Remove the summary"
              title="Remove the summary"
              className="tap press rounded p-1 hover:text-accent"
            >
              <X size={12} />
            </button>
          </span>
        )}
      </div>
      {writing && !text ? (
        <span className="flex items-center gap-2 text-muted">
          <Loader2 size={13} className="animate-spin" /> Summarising…
        </span>
      ) : (
        <span className={clsx(writing && 'opacity-50')}>
          <TextLinks text={text} />
        </span>
      )}
    </div>
  )
}
