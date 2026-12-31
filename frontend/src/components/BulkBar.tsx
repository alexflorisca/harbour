import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FolderInput, Hash, Notebook, Pin, RotateCcw, Trash2, X } from 'lucide-react'
import { useState, type MouseEvent, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api, type BulkAction, type ListItem } from '../api'
import { ask } from '../lib/ask'
import { showError } from '../lib/showError'
import { plural } from '../lib/format'
import PopMenu, { PopMenuItem } from './PopMenu'
import { MoveSheet } from './drive/MoveSheet'
import { dropFromTidy } from '../lib/tidy'
import { sayDone } from '../lib/undo'

/** Actions for the items selected in the list. */
export default function BulkBar({
  ids,
  inTrash,
  chosen,
  driveIds,
  inDrive,
  onDone,
}: {
  ids: string[]
  inTrash: boolean
  /** Those of them that are loaded, as they are now: what an Undo puts back. */
  chosen: ListItem[]
  /** The files among them that can be moved to another Drive folder; empty outside Drive. */
  driveIds: string[]
  /** How many of them go to the trash in Google Drive as well. */
  inDrive: number
  onDone: () => void
}) {
  const qc = useQueryClient()
  const allPinned = chosen.every((i) => i.pinned)
  const notebooks = useQuery({ queryKey: ['notebooks'], queryFn: api.notebooks })
  const [menu, setMenu] = useState<{ kind: 'move' | 'tag'; anchor: HTMLElement } | null>(null)
  const [moving, setMoving] = useState(false)
  const [tag, setTag] = useState('')
  const run = useMutation({
    mutationFn: (body: Change) => api.bulk({ ids, ...body }),
    onSuccess: (r, body) => {
      const refresh = () => {
        for (const key of ['items', 'stats', 'notebooks', 'tags', 'item', 'duplicates']) qc.invalidateQueries({ queryKey: [key] })
      }
      if (body.action === 'trash') dropFromTidy(qc, ids)
      refresh()
      const n = plural(r.count, 'item')
      const message: Record<BulkAction, string> = {
        trash: `Moved ${n} to trash`,
        restore: `Restored ${n}`,
        delete: `Deleted ${n}`,
        pin: `Pinned ${n}`,
        unpin: `Unpinned ${n}`,
        move: `Moved ${n}`,
        tag: `Tagged ${n}`,
        untag: `Removed tag from ${n}`,
      }
      const undo = howToUndo(ids, chosen, body)
      if (undo) sayDone(message[body.action], undo, refresh)
      else toast.success(message[body.action])
      setMenu(null)
      onDone()
    },
    onError: showError,
  })

  const trash = async () => {
    const files = plural(inDrive, 'file')
    const sure =
      !inDrive ||
      (await ask({
        title: `Move ${plural(ids.length, 'item')} to trash?`,
        body: `${inDrive === ids.length ? 'They go' : `${files} of them ${inDrive === 1 ? 'goes' : 'go'}`} to the trash in Google Drive too, which empties it after 30 days.`,
        action: 'Move to trash',
      }))
    if (sure) run.mutate({ action: 'trash' })
  }

  return (
    <div className="relative flex items-center gap-1">
      <button
        onClick={onDone}
        aria-label="Clear selection"
        className="press grid size-9 place-items-center rounded-full text-muted hover:bg-raised hover:text-ink md:size-8"
      >
        <X className="size-5 md:size-4" />
      </button>
      <span className="mr-auto text-sm font-medium">{ids.length} selected</span>
      {inTrash ? (
        <>
          <Action icon={<RotateCcw size={15} />} label="Restore" onClick={() => run.mutate({ action: 'restore' })} />
          <Action
            icon={<Trash2 size={15} />}
            label="Delete forever"
            danger
            onClick={async () =>
              (await ask({
                title: `Delete ${plural(ids.length, 'item')} for good?`,
                body: ids.length === 1 ? 'It can’t be brought back after this.' : 'They can’t be brought back after this.',
                action: 'Delete',
                danger: true,
              })) && run.mutate({ action: 'delete' })
            }
          />
        </>
      ) : (
        <>
          {driveIds.length > 0 && <Action icon={<FolderInput size={15} />} label="Move to folder" onClick={() => setMoving(true)} />}
          <Action
            icon={driveIds.length > 0 ? <Notebook size={15} /> : <FolderInput size={15} />}
            label="Move to notebook"
            onClick={(e) => setMenu({ kind: 'move', anchor: e.currentTarget })}
          />
          <Action icon={<Hash size={15} />} label="Add tag" onClick={(e) => setMenu({ kind: 'tag', anchor: e.currentTarget })} />
          <Action
            icon={<Pin size={15} className={allPinned ? 'fill-current' : ''} />}
            label={allPinned ? 'Unpin' : 'Pin'}
            onClick={() => run.mutate({ action: allPinned ? 'unpin' : 'pin' })}
          />
          <Action icon={<Trash2 size={15} />} label="Move to trash" onClick={trash} />
        </>
      )}
      {moving && <MoveSheet ids={driveIds} name={plural(driveIds.length, 'file')} onClose={() => setMoving(false)} onMoved={onDone} />}
      {menu && (
        <PopMenu label={menu.kind === 'move' ? 'Move to notebook' : 'Add tag'} heading anchor={menu.anchor} onClose={() => setMenu(null)}>
          {menu.kind === 'move' ? (
            <>
              {notebooks.data?.map((n) => (
                <PopMenuItem key={n.id} onClick={() => run.mutate({ action: 'move', notebook_id: n.id })}>
                  {n.name}
                </PopMenuItem>
              ))}
              <PopMenuItem onClick={() => run.mutate({ action: 'move', notebook_id: null })}>No notebook</PopMenuItem>
            </>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (tag.trim()) run.mutate({ action: 'tag', tag: tag.trim() }, { onSuccess: () => setTag('') })
              }}
            >
              <input
                autoFocus
                value={tag}
                onChange={(e) => setTag(e.target.value)}
                enterKeyHint="done"
                aria-label="Tag name"
                placeholder="Tag name, then Enter"
                className="w-full rounded-lg bg-transparent px-2.5 py-1.5 text-sm outline-none"
              />
            </form>
          )}
        </PopMenu>
      )}
    </div>
  )
}

type Change = { action: BulkAction; notebook_id?: string | null; tag?: string }

/** What puts these items back as they were, or null when it can't be done for all of them. */
function howToUndo(ids: string[], was: ListItem[], { action, tag }: Change): (() => Promise<unknown>) | null {
  if (action === 'trash') return () => api.bulk({ ids, action: 'restore' })
  if (action === 'restore') return () => api.bulk({ ids, action: 'trash' })
  if (action === 'delete' || was.length < ids.length) return null
  const only = (some: ListItem[], change: Change) => (some.length ? api.bulk({ ids: some.map((i) => i.id), ...change }) : Promise.resolve())
  if (action === 'pin' || action === 'unpin')
    return () =>
      only(
        was.filter((i) => i.pinned === (action === 'unpin')),
        { action: action === 'pin' ? 'unpin' : 'pin' },
      )
  if (action === 'move')
    return async () => {
      // Each goes back to the notebook it came from.
      for (const notebook_id of new Set(was.map((i) => i.notebook_id)))
        await only(
          was.filter((i) => i.notebook_id === notebook_id),
          { action: 'move', notebook_id },
        )
    }
  const had = (i: ListItem) => i.tags.some((t) => t.toLowerCase() === tag?.toLowerCase())
  return () =>
    only(
      was.filter((i) => had(i) === (action === 'untag')),
      { action: action === 'tag' ? 'untag' : 'tag', tag },
    )
}

function Action({
  icon,
  label,
  onClick,
  danger,
}: {
  icon: ReactNode
  label: string
  onClick: (e: MouseEvent<HTMLButtonElement>) => void
  danger?: boolean
}) {
  return (
    <button
      onClick={onClick}
      title={label}
      aria-label={label}
      className={`press grid size-9 place-items-center rounded-full hover:bg-raised md:size-8 [&_svg]:size-[20px] md:[&_svg]:size-[16px] ${danger ? 'text-danger' : 'text-muted hover:text-ink'}`}
    >
      {icon}
    </button>
  )
}
