import clsx from 'clsx'
import { ImagePlus, MoreHorizontal, Pencil, Trash2 } from 'lucide-react'
import { useState } from 'react'
import PopMenu, { PopMenuItem } from '../../components/PopMenu'
import { type Notebook } from '../../api'
import { ago, plural } from '../../lib/format'
import { row as marked } from '../../lib/rows'
import { Cover } from './Cover'

export function NotebookCard({
  notebook: nb,
  row,
  delay,
  keptBy,
  onOpen,
  onRename,
  onCover,
  onDelete,
}: {
  notebook: Notebook
  /** As a list row: a small cover beside the name, instead of a card. */
  row?: boolean
  delay: number
  keptBy?: string
  onOpen: () => void
  onRename: () => void
  onCover: () => void
  onDelete: () => void
}) {
  const [menu, setMenu] = useState<HTMLElement | null>(null)
  const [failed, setFailed] = useState(false)
  const photo = failed ? null : nb.cover
  const notes = plural(nb.count, 'note')
  return (
    <li className="group relative animate-enter" style={{ animationDelay: `${delay}ms` }}>
      <button
        {...marked()}
        onClick={onOpen}
        className={clsx(
          'press row-card w-full overflow-hidden text-left transition',
          row ? 'flex items-center gap-3 rounded-xl p-2 pr-12 hover:bg-panel' : 'block rounded-2xl bg-panel shadow-card hover:shadow-lift',
        )}
      >
        <div className={clsx('relative shrink-0 overflow-hidden bg-raised', row ? 'h-10 w-14 rounded-lg' : 'aspect-[16/10]')}>
          {photo ? (
            <img src={photo} alt="" loading="lazy" onError={() => setFailed(true)} className="size-full object-cover" />
          ) : (
            <Cover name={nb.name} drawing={nb.drawing ?? []} />
          )}
        </div>
        <div className={clsx('min-w-0', !row && 'px-3 py-2.5')}>
          <p className="truncate text-sm font-medium text-ink">{nb.name}</p>
          <p className="truncate text-xs text-muted">
            {notes}
            {nb.updated_at ? ` · ${ago(nb.updated_at)}` : ''}
            {keptBy && keptBy !== nb.name ? ` · ${keptBy}` : ''}
          </p>
        </div>
      </button>
      <button
        onClick={(e) => setMenu(e.currentTarget)}
        aria-label={`Change ${nb.name}`}
        aria-haspopup="menu"
        aria-expanded={!!menu}
        className={clsx(
          'tap absolute right-2 rounded-full p-1.5 transition',
          row
            ? 'top-1/2 -translate-y-1/2 text-muted hover:bg-raised hover:text-ink'
            : 'top-2 bg-panel/75 text-muted backdrop-blur hover:bg-panel hover:text-ink',
          !menu && 'on-hover',
        )}
      >
        <MoreHorizontal size={16} />
      </button>
      {menu && (
        <PopMenu label={`Change ${nb.name}`} width="w-52" anchor={menu} onClose={() => setMenu(null)}>
          <PopMenuItem icon={<ImagePlus size={15} />} onClick={() => (setMenu(null), onCover())}>
            Change cover
          </PopMenuItem>
          {!keptBy && (
            <>
              <PopMenuItem icon={<Pencil size={15} />} onClick={() => (setMenu(null), onRename())}>
                Rename
              </PopMenuItem>
              <PopMenuItem icon={<Trash2 size={15} />} onClick={() => (setMenu(null), onDelete())}>
                Delete
              </PopMenuItem>
            </>
          )}
          {keptBy && <p className="px-2.5 py-1.5 text-xs text-muted">{keptBy} keeps this notebook, so it keeps its name.</p>}
          {nb.cover_credit && <p className="border-t border-line px-2.5 pt-1.5 pb-1 text-xs text-faint">{nb.cover_credit}</p>}
        </PopMenu>
      )}
    </li>
  )
}
