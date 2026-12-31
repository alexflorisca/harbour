import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, Folder, FolderPlus } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '../../api'
import { askText } from '../../lib/ask'
import { showError } from '../../lib/showError'
import { sayDone } from '../../lib/undo'
import { PlaceholderRows } from '../Placeholder'
import SheetHeader from '../SheetHeader'
import Sheet from '../Sheet'
import { refreshDrive } from './refresh'

/** Each file to the folder it was in, a folder at a time. */
async function putBack(were: Record<string, string>) {
  for (const folder of new Set(Object.values(were))) {
    await api.driveMove(
      Object.keys(were).filter((id) => were[id] === folder),
      folder,
    )
  }
}

/** Picks the Drive folder to move files or a folder to. */
export function MoveSheet({ ids, name, onClose, onMoved }: { ids: string[]; name: string; onClose: () => void; onMoved?: () => void }) {
  const qc = useQueryClient()
  const [at, setAt] = useState('root')
  const folder = useQuery({
    queryKey: ['items', 'drive-folder', at === 'root' ? null : at],
    queryFn: () => api.driveBrowse(at === 'root' ? undefined : at),
    placeholderData: (was) => was,
  })
  const move = useMutation({
    mutationFn: (to: { id: string; name: string }) => api.driveMove(ids, to.id),
    onSuccess: ({ were }, to) => {
      refreshDrive(qc)
      const said = `Moved to ${to.name}`
      // Only what Drive said where it came from can go back there.
      if (Object.keys(were).length)
        sayDone(
          said,
          () => putBack(were),
          () => refreshDrive(qc),
        )
      else toast.success(said)
      onMoved?.()
      onClose()
    },
    onError: showError,
  })
  const data = folder.data
  const newFolder = async () => {
    const called = await askText({ title: 'New folder', action: 'Create', input: { placeholder: 'Name' } })
    if (!called) return
    try {
      const made = await api.driveNewFolder(called, at)
      refreshDrive(qc)
      setAt(made.id)
    } catch (e) {
      showError(e)
    }
  }
  return (
    <Sheet label="Move" onClose={onClose}>
      <SheetHeader title={`Move “${name}”`} onClose={onClose} />
      <nav className="mt-2 flex flex-wrap items-center gap-1 text-sm text-muted">
        <button onClick={() => setAt('root')} className="rounded-lg px-1 py-1 hover:text-ink">
          My Drive
        </button>
        {data?.path.map((p) => (
          <span key={p.id} className="flex min-w-0 items-center gap-1">
            <ChevronRight size={12} className="shrink-0 text-faint" />
            <button onClick={() => setAt(p.id)} className="truncate rounded-lg px-1 py-1 hover:text-ink">
              {p.name}
            </button>
          </span>
        ))}
      </nav>
      <div className="-mx-2 mt-1 min-h-40 flex-1 overflow-y-auto">
        {folder.isPending && <PlaceholderRows rows={4} lines={1} />}
        {folder.isError && <p className="px-2 py-3 text-sm text-muted">{(folder.error as Error).message}</p>}
        {data?.folders
          .filter((f) => !ids.includes(f.id))
          .map((f) => (
            <button
              key={f.id}
              onClick={() => setAt(f.id)}
              className="flex w-full items-center gap-3 rounded-lg px-2 py-2.5 text-left text-[0.9375rem] hover:bg-raised md:py-1.5 md:text-sm"
            >
              <Folder size={16} className="shrink-0 fill-accent/15 text-accent" />
              <span className="min-w-0 flex-1 truncate">{f.name}</span>
              <ChevronRight size={14} className="shrink-0 text-faint" />
            </button>
          ))}
        {data && !data.folders.length && <p className="px-2 py-3 text-sm text-faint">No folders in here.</p>}
      </div>
      <div className="mt-4 flex items-center gap-2">
        <button onClick={newFolder} disabled={!data?.can.add} className="btn-text flex">
          <FolderPlus size={15} /> New folder
        </button>
        <button
          onClick={() => data && move.mutate(at === 'root' ? { id: 'root', name: 'My Drive' } : data.folder)}
          disabled={!data?.can.add || folder.isPlaceholderData || move.isPending}
          className="btn-primary ml-auto min-w-0 truncate"
        >
          {move.isPending ? 'Moving…' : 'Move here'}
        </button>
      </div>
    </Sheet>
  )
}
