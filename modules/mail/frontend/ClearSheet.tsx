import { useQueryClient } from '@tanstack/react-query'
import { Archive, Loader2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import SheetHeader from '@/components/SheetHeader'
import Sheet from '@/components/Sheet'
import { plural, smartDate } from '@/lib/format'
import { api, BOX_LABEL, FOLDED, isFolded, type Box, type Inbox, type Thread } from './api'
import { KEY, newBatch, undo, useArchive } from './archive'
import { wrote } from './days'
import { persist } from './persist'

/** Before clearing: every email that would go, ticked, to untick any to keep, and older read mail as an option. */
export function ClearSheet({ v, account, onClose }: { v: Inbox; account: string | null; onClose: () => void }) {
  const qc = useQueryClient()
  const archive = useArchive()
  const d = v.dealt_with!
  const groups = [{ box: 'important' as Box, threads: wrote(v) }, ...FOLDED.map((box) => ({ box: box as Box, threads: v[box] ?? [] }))]
    .map((g) => ({ ...g, threads: g.threads.filter((t) => t.dealt_with) }))
    .filter((g) => g.threads.length)
  const all = groups.flatMap((g) => g.threads)
  const [kept, setKept] = useState<Set<string>>(new Set())
  const [older, setOlder] = useState(false)
  const [busy, setBusy] = useState(false)
  const chosen = all.filter((t) => !kept.has(t.id))
  const toggle = (id: string) => setKept((k) => (k.has(id) ? (k.delete(id), new Set(k)) : new Set(k).add(id)))
  const go = async () => {
    setBusy(true)
    if (older) {
      // Older mail isn't on the page, so it goes in one request with the chosen conversations.
      const batch = newBatch()
      try {
        const ids = chosen.map((t) => t.id)
        const { archived } = await persist(() => api.archive(ids, batch, true, account))
        // None are left to archive when an earlier try did it but its answer was lost.
        const what = plural(archived || count, 'email')
        toast(`Archived ${what}`, {
          action: { label: 'Undo', onClick: () => undo(qc, batch, what) },
        })
      } catch (e) {
        toast.error('Couldn’t archive them', { description: (e as Error).message })
      }
      qc.invalidateQueries({ queryKey: KEY })
    } else if (chosen.length) {
      archive(chosen)
    }
    setBusy(false)
    onClose()
  }
  const why = (t: Thread) => (isFolded(t.box) ? 'Read' : t.answered ? 'You replied' : `Quiet since ${smartDate(t.at)}`)
  const count = chosen.length + (older ? d.older : 0)
  return (
    <Sheet label="Review before archiving" onClose={onClose} size="lg" swipeToClose={!busy && !kept.size}>
      <SheetHeader title="Review before archiving" onClose={onClose} />
      <p className="mt-1 text-sm text-muted">
        These look done. Untick any you want to keep in the inbox. Archived mail stays in your mailbox, out of the inbox.
      </p>
      <div className="-mx-5 mt-3 min-h-0 flex-1 overflow-y-auto px-5">
        {groups.map((g) => (
          <section key={g.box} className="mb-3">
            <h3 className="mb-1 flex items-center gap-2 group-label">
              {BOX_LABEL[g.box]}
              <button
                onClick={() => {
                  const allKept = g.threads.every((t) => kept.has(t.id))
                  setKept((k) => {
                    const next = new Set(k)
                    g.threads.forEach((t) => (allKept ? next.delete(t.id) : next.add(t.id)))
                    return next
                  })
                }}
                className="tap font-normal text-muted hover:text-ink"
              >
                {g.threads.every((t) => kept.has(t.id)) ? 'Tick all' : 'Untick all'}
              </button>
            </h3>
            <ul className="divide-y divide-line/60">
              {g.threads.map((t) => (
                <li key={t.id}>
                  <label className="flex cursor-pointer items-center gap-3 py-2">
                    <input type="checkbox" checked={!kept.has(t.id)} onChange={() => toggle(t.id)} className="size-4 shrink-0" />
                    <span className="min-w-0 flex-1">
                      <span className="flex items-baseline gap-2">
                        <span className="min-w-0 flex-1 truncate text-sm font-medium">{t.sender}</span>
                        <span className="shrink-0 text-xs text-faint">{why(t)}</span>
                      </span>
                      <span className="block truncate text-sm text-muted">{t.subject}</span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          </section>
        ))}
        {!all.length && <p className="py-2 text-sm text-muted">Nothing from the last month looks done.</p>}
        {d.older > 0 && (
          <label className="mt-1 mb-2 flex items-center gap-3 border-t border-line/60 pt-3 text-sm">
            <input type="checkbox" checked={older} onChange={(e) => setOlder(e.target.checked)} className="size-4 shrink-0" />
            <span>
              Also {d.older} read {d.older === 1 ? 'email' : 'emails'} older than a month
              <span className="block text-xs text-muted">Not listed here. Unread and starred mail stays.</span>
            </span>
          </label>
        )}
      </div>
      <div className="mt-4 flex items-center justify-end gap-2 border-t border-line/60 pt-3">
        <button onClick={onClose} className="btn-text">
          Cancel
        </button>
        <button onClick={go} disabled={busy || count === 0} className="btn-primary">
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Archive size={15} />} Archive {count}
        </button>
      </div>
    </Sheet>
  )
}
