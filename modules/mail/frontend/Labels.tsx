import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Folder } from 'lucide-react'
import { toast } from 'sonner'
import SheetHeader from '@/components/SheetHeader'
import Sheet from '@/components/Sheet'
import { PlaceholderRows } from '@/components/Placeholder'
import { showError } from '@/lib/showError'
import { api, type Conversation, type Label } from './api'
import { KEY, newBatch } from './archive'

/** The person's own labels, to put on a conversation or take off it. Each tick is saved as it's made. */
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
        {labels.data?.labels.length === 0 && <p className="px-2 py-3 text-sm text-muted">You have no labels yet.</p>}
      </div>
    </Sheet>
  )
}

/** The folders of a mailbox that keeps each email in one, to move a conversation to. */
export function Folders({ c, onClose }: { c: Conversation; onClose: () => void }) {
  const qc = useQueryClient()
  const folders = useQuery({ queryKey: ['mail-labels', c.account_id], queryFn: () => api.labels(c.account_id) })
  const refresh = () => {
    qc.invalidateQueries({ queryKey: KEY })
    qc.invalidateQueries({ queryKey: ['mail-find'] })
  }
  const move = async (to: Label) => {
    onClose()
    const batch = newBatch()
    try {
      await api.setLabels(c.id, [to.id], [], batch)
      refresh()
      const undo = async () => {
        try {
          await api.undo(batch)
          toast('Put back')
        } catch (e) {
          showError(e)
        }
        refresh()
      }
      toast.success(`Moved to ${to.name}`, { action: { label: 'Undo', onClick: () => void undo() } })
    } catch (e) {
      refresh()
      showError(e)
    }
  }
  return (
    <Sheet label="Move to folder" onClose={onClose}>
      <SheetHeader title="Move to folder" onClose={onClose} />
      <div className="-mx-2 mt-2 min-h-0 overflow-y-auto">
        {folders.isPending && <PlaceholderRows rows={3} lines={1} />}
        {folders.isError && <p className="px-2 py-3 text-sm text-muted">Couldn’t load your folders. {(folders.error as Error).message}</p>}
        {folders.data?.labels.map((f) => (
          <button
            key={f.id}
            onClick={() => void move(f)}
            className="flex w-full items-center gap-3 rounded-lg px-2 py-2.5 text-left text-[0.9375rem] hover:bg-raised md:py-1.5 md:text-sm"
          >
            <Folder size={16} className="shrink-0 text-faint" />
            <span className="min-w-0 flex-1 truncate">{f.name}</span>
            {c.labels.includes(f.id) && <Check size={16} aria-label="It’s here" className="shrink-0 text-accent" />}
          </button>
        ))}
        {folders.data?.labels.length === 0 && <p className="px-2 py-3 text-sm text-muted">You have no folders of your own yet.</p>}
      </div>
    </Sheet>
  )
}
