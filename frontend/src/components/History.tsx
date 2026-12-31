import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type Item } from '../api'
import { ago, longDate } from '../lib/format'
import Sheet from './Sheet'
import SheetHeader from './SheetHeader'
import { PlaceholderRows } from './Placeholder'
import { PhoneLinks } from './TextLinks'
import { showError } from '../lib/showError'

/** Earlier versions of a note, with a preview and one-click restore. */
export default function History({ item, onClose, onRestored }: { item: Item; onClose: () => void; onRestored: () => void }) {
  const qc = useQueryClient()
  const revisions = useQuery({ queryKey: ['item', item.id, 'revisions'], queryFn: () => api.revisions(item.id) })
  const [selected, setSelected] = useState<number | null>(null)
  const chosen = selected ?? revisions.data?.[0]?.id ?? null
  const revision = useQuery({
    queryKey: ['item', item.id, 'revisions', chosen],
    queryFn: () => api.revision(item.id, chosen!),
    enabled: chosen !== null,
  })
  const restore = useMutation({
    mutationFn: (id: number) => api.restoreRevision(item.id, id),
    onSuccess: (restored) => {
      qc.setQueryData(['item', item.id], restored)
      qc.invalidateQueries({ queryKey: ['items'] })
      qc.invalidateQueries({ queryKey: ['item', item.id, 'revisions'] })
      onRestored()
      toast.success('Earlier version restored', { description: 'The version it replaced is kept in history.' })
      onClose()
    },
    onError: showError,
  })

  return (
    <Sheet label="Version history" onClose={onClose} size="viewer" bare>
      <div className="border-b border-line px-5 pt-1 pb-3 md:pt-4">
        <SheetHeader title="Version history" onClose={onClose} />
        <p className="truncate text-sm text-muted">{item.title || 'Untitled'}</p>
      </div>
      {revisions.isLoading ? (
        <PlaceholderRows rows={4} lines={1} className="min-h-60 px-4 pt-2" />
      ) : !revisions.data?.length ? (
        <p className="grid min-h-60 place-items-center p-8 text-center text-sm text-faint">
          No earlier versions yet. Versions are kept as you edit, and before any automatic change.
        </p>
      ) : (
        <div className="flex h-[70vh] min-h-0 flex-col md:flex-row">
          <ul className="max-h-40 shrink-0 overflow-y-auto border-b border-line p-2 md:max-h-none md:w-64 md:border-r md:border-b-0">
            {revisions.data.map((r) => (
              <li key={r.id}>
                <button
                  onClick={() => setSelected(r.id)}
                  className={clsx('w-full rounded-lg px-3 py-2 text-left', r.id === chosen ? 'bg-accent-soft' : 'hover:bg-raised')}
                >
                  <span className="block text-sm font-medium">{ago(r.created_at)}</span>
                  <span className="block truncate text-xs text-muted">{r.title || 'Untitled'}</span>
                </button>
              </li>
            ))}
          </ul>
          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <div className="flex-1 overflow-y-auto p-5">
              {revision.data ? (
                <>
                  <p className="text-xs text-faint">{longDate(revision.data.created_at)}</p>
                  <h3 className="mt-1 text-xl font-semibold">{revision.data.title || 'Untitled'}</h3>
                  <p className="mt-4 text-sm leading-relaxed whitespace-pre-wrap text-ink">
                    <PhoneLinks text={revision.data.body_text} />
                  </p>
                </>
              ) : (
                <PlaceholderRows rows={3} lines={3} />
              )}
            </div>
            <footer className="flex justify-end border-t border-line px-5 py-3">
              <button
                disabled={chosen === null || restore.isPending}
                onClick={() => chosen !== null && restore.mutate(chosen)}
                className="btn-primary flex"
              >
                <RotateCcw size={14} /> Restore this version
              </button>
            </footer>
          </div>
        </div>
      )}
    </Sheet>
  )
}
