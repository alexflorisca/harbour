import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertCircle, Loader2, RotateCcw } from 'lucide-react'
import { api } from '../api'
import { jobLabel } from '../lib/jobs'
import { useNav } from '../lib/nav'
import { useEscape } from '../lib/useKeydown'

/** What the server is working on in the background, opened from the sidebar. */
export default function JobsPanel({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient()
  const nav = useNav()
  const summary = useQuery({ queryKey: ['jobs', 'summary'], queryFn: api.jobsSummary, refetchInterval: 2000 })
  const retry = useMutation({
    mutationFn: api.retryFailed,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['jobs'] })
      qc.invalidateQueries({ queryKey: ['stats'] })
    },
  })
  const data = summary.data
  const open = (id: string | null) => {
    if (!id) return
    nav.go({ item: id })
    onClose()
  }

  useEscape(onClose)
  return (
    <>
      <div className="fixed inset-0 z-30" onClick={onClose} />
      <div className="absolute bottom-full left-2 z-40 mb-1 max-h-[60vh] w-72 overflow-y-auto origin-bottom-left popover animate-pop p-3 text-sm">
        <h3 className="section-title mb-2">Background work</h3>
        {!data ? (
          <Loader2 size={14} className="animate-spin text-faint" />
        ) : (
          <>
            {data.running.map((j) => (
              <button key={j.id} onClick={() => open(j.item_id)} className="flex w-full items-center gap-2 py-1 text-left">
                <span aria-hidden className="grid size-3 shrink-0 place-items-center">
                  <span className="size-1.5 rounded-full bg-accent" />
                </span>
                <span className="min-w-0 truncate">
                  {jobLabel(j.type)}
                  {j.title && <span className="text-muted"> · {j.title}</span>}
                </span>
              </button>
            ))}
            {Object.entries(data.queued).map(([type, n]) => (
              <div key={type} className="flex justify-between py-0.5 text-muted">
                <span>{jobLabel(type)}</span>
                <span className="tabular-nums">{n} waiting</span>
              </div>
            ))}
            {!data.running.length && !Object.keys(data.queued).length && <p className="text-muted">Nothing running</p>}
            {data.failed_total > 0 && (
              <div className="mt-3 border-t border-line pt-2">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5 text-danger">
                    <AlertCircle size={13} /> {data.failed_total} couldn’t be processed
                  </span>
                  <button
                    onClick={() => retry.mutate()}
                    disabled={retry.isPending}
                    className="tap flex items-center gap-1 text-xs text-accent hover:underline"
                  >
                    <RotateCcw size={11} /> Try again
                  </button>
                </div>
                <ul className="mt-1 space-y-1">
                  {data.failed.slice(0, 6).map((j) => (
                    <li key={j.id}>
                      <button onClick={() => open(j.item_id)} className="w-full text-left text-xs text-faint hover:text-ink">
                        <span className="text-muted">{jobLabel(j.type)}</span>
                        {j.title && ` · ${j.title}`}
                        {j.error && <span className="block truncate">{j.error}</span>}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}
      </div>
    </>
  )
}
