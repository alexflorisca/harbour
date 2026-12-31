import { Plus } from 'lucide-react'
import { EmptyState } from '../components/EmptyState'
import { keys as named } from '../lib/keys'
import { parts, useHints, type AppAction } from '../lib/shortcuts'

/** Beside the list on a computer, before anything is picked from it. */
export function NothingOpen({ onNewNote }: { onNewNote: () => void }) {
  const { hint } = useHints()
  const shown: [AppAction, string][] = [
    ['app.search', 'Search'],
    ['app.note', 'New note'],
    ['app.ai', 'Quick add'],
  ]
  return (
    <div className="flex h-full flex-col items-center justify-center">
      <EmptyState
        scene="page"
        title="Nothing open"
        className="py-10"
        action={
          <button onClick={onNewNote} className="btn-primary">
            <Plus size={15} /> New note
          </button>
        }
      >
        Pick something from the list, or drop files anywhere to add them. Scans and recordings become searchable text.
      </EmptyState>
      <div className="mt-6 flex animate-enter flex-wrap justify-center gap-2 text-xs text-muted touch:hidden">
        {shown.map(([id, label]) => {
          const keys = hint(id)
          return keys && <Shortcut key={id} keys={parts(keys)} label={label} />
        })}
      </div>
    </div>
  )
}

function Shortcut({ keys, label }: { keys: string[]; label: string }) {
  return (
    <span className="flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5">
      {keys.map((k) => (
        <kbd key={k} className="rounded bg-raised px-1.5 py-0.5 font-sans text-2xs text-ink">
          {named(k).replace(/\+$/, '')}
        </kbd>
      ))}
      <span className="ml-1">{label}</span>
    </span>
  )
}
