import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { ChevronRight, Plus } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { api, type Item } from '../../api'
import Collapse from '../Collapse'

// Stays as left while the app is open, so opening the next note doesn't undo the choice.
let detailsOpenNow = false

/** Notebook, tags and reminders folded into one faint line under the title, opened with a tap. */
export default function Details({ item, children }: { item: Item; children: ReactNode }) {
  const [open, setOpen] = useState(() => detailsOpenNow)
  const notebooks = useQuery({ queryKey: ['notebooks'], queryFn: api.notebooks })
  const notebook = notebooks.data?.find((nb) => nb.id === item.notebook_id)?.name
  const tags = [...item.tags, ...(item.auto_tags ?? [])]
  const parts = [notebook, ...tags.slice(0, 3).map((t) => `#${t}`), tags.length > 3 ? `+${tags.length - 3}` : null].filter(Boolean)
  return (
    <div className="mt-2">
      <button
        onClick={() => {
          detailsOpenNow = !open
          setOpen(!open)
        }}
        aria-expanded={open}
        className="group tap flex max-w-full items-center gap-1.5 rounded-lg py-1 text-xs text-faint transition hover:text-ink"
      >
        {/* Open, the notebook and tags are just below, so the line doesn't say them twice. */}
        <span className="truncate">{parts.length && !open ? parts.join('  ·  ') : 'Notebook, tags and reminders'}</span>
        <ChevronRight size={13} className={clsx('shrink-0 transition-transform duration-300 ease-spring', open && 'rotate-90')} />
      </button>
      <Collapse open={open}>{children}</Collapse>
    </div>
  )
}

/** One-click filing, from the notebook of the items most like this one. */
export function Suggested({ item, onNotebook }: { item: Item; onNotebook: (id: string) => void }) {
  const suggestions = useQuery({
    queryKey: ['item', item.id, 'suggestions', item.notebook_id],
    queryFn: () => api.suggestions(item.id),
    enabled: !item.notebook_id,
    staleTime: 5 * 60_000,
  })
  const notebook = suggestions.data?.notebook
  if (!notebook || item.notebook_id) return null
  return (
    <button
      className="flex items-center gap-1 rounded-full border border-dashed border-accent/40 px-2 py-0.5 text-xs text-accent hover:bg-accent-soft"
      onClick={() => onNotebook(notebook.id)}
      title="Move to this notebook"
    >
      <Plus size={11} /> {notebook.name}
    </button>
  )
}
