import { useQuery, useQueryClient } from '@tanstack/react-query'
import SheetHeader from '@/components/SheetHeader'
import Sheet from '@/components/Sheet'
import { PlaceholderRows } from '@/components/Placeholder'
import { showError } from '@/lib/showError'
import { api, type Conversation } from './api'

/** The person's own Gmail labels, to put on a conversation or take off it. Each tick is saved as it's made. */
export function Labels({ c, onClose }: { c: Conversation; onClose: () => void }) {
  const qc = useQueryClient()
  const labels = useQuery({ queryKey: ['mail-labels', c.account_id], queryFn: () => api.labels(c.account_id) })
  const key = ['mail', 'thread', c.id]
  const set = async (id: string, on: boolean) => {
    const mark = (put: boolean) =>
      qc.setQueryData<Conversation>(key, (was) => was && { ...was, labels: put ? [...was.labels, id] : was.labels.filter((x) => x !== id) })
    mark(on)
    try {
      await api.setLabels(c.id, on ? [id] : [], on ? [] : [id])
      qc.invalidateQueries({ queryKey: ['mail-find'] })
    } catch (e) {
      mark(!on)
      showError(e)
    }
  }
  return (
    <Sheet label="Labels" onClose={onClose}>
      <SheetHeader title="Labels" onClose={onClose} />
      <div className="-mx-2 mt-2 min-h-0 overflow-y-auto">
        {labels.isPending && <PlaceholderRows rows={3} lines={1} />}
        {labels.isError && <p className="px-2 py-3 text-sm text-muted">Couldn’t load your labels. {(labels.error as Error).message}</p>}
        {labels.data?.labels.map((l) => (
          <label key={l.id} className="flex cursor-pointer items-center gap-3 rounded-lg px-2 py-2.5 text-[0.9375rem] hover:bg-raised md:py-1.5 md:text-sm">
            <input type="checkbox" checked={c.labels.includes(l.id)} onChange={(e) => set(l.id, e.target.checked)} className="size-4" />
            <span className="truncate">{l.name}</span>
          </label>
        ))}
        {labels.data?.labels.length === 0 && <p className="px-2 py-3 text-sm text-muted">You have no labels in Gmail.</p>}
      </div>
    </Sheet>
  )
}
