import { Plus, ScanLine, Upload } from 'lucide-react'
import { useRef } from 'react'
import { EmptyState } from '../components/EmptyState'
import { keys as named } from '../lib/keys'
import { useHasCamera } from '../lib/useHasCamera'
import { parts, useHints, type AppAction } from '../lib/shortcuts'

/** Adding a receipt from a picture or PDF of it. `onScan` opens the document scanner, where there is one. */
export interface AddReceipt {
  onFiles: (files: File[]) => void
  onScan?: () => void
}

interface Props {
  onNewNote: () => void
  /** What a new note is here, as on its button: "New note", "New receipt". */
  newLabel: string
  /** On the Receipts notebook. */
  addReceipt?: AddReceipt
}

/** Beside the list on a computer, before anything is picked from it. */
export function NothingOpen({ onNewNote, newLabel, addReceipt }: Props) {
  const { hint } = useHints()
  const shown: [AppAction, string][] = [
    ['app.search', 'Search'],
    ['app.note', newLabel],
    ['app.ai', 'Quick add'],
  ]
  return (
    <div className="flex h-full flex-col items-center justify-center">
      {addReceipt ? (
        <Receipts {...addReceipt} onNew={onNewNote} />
      ) : (
        <EmptyState
          scene="page"
          title="Nothing open"
          className="py-10"
          action={
            <button onClick={onNewNote} className="btn-primary">
              <Plus size={15} /> {newLabel}
            </button>
          }
        >
          Pick something from the list, or drop files anywhere to add them. Scans and recordings become searchable text.
        </EmptyState>
      )}
      <div className="mt-6 flex animate-enter flex-wrap justify-center gap-2 text-xs text-muted touch:hidden">
        {shown.map(([id, label]) => {
          const keys = hint(id)
          return keys && <Shortcut key={id} keys={parts(keys)} label={label} />
        })}
      </div>
    </div>
  )
}

function Receipts({ onFiles, onScan, onNew }: AddReceipt & { onNew: () => void }) {
  const picker = useRef<HTMLInputElement>(null)
  const hasCamera = useHasCamera()
  // In a tablet's browser the file picker offers the camera as well as saved photos and files.
  const pick = () => picker.current?.click()
  return (
    <EmptyState
      scene="receipt"
      title="Add a receipt"
      className="py-10"
      action={
        <div className="flex flex-wrap justify-center gap-2">
          <button onClick={hasCamera && onScan ? onScan : pick} className="btn-primary">
            {hasCamera ? <ScanLine size={15} /> : <Upload size={15} />} {hasCamera ? 'Scan receipt' : 'Upload receipt'}
          </button>
          <button onClick={onNew} className="btn-soft">
            <Plus size={15} /> New receipt
          </button>
          <input
            ref={picker}
            type="file"
            accept="image/*,.heic,.heif,application/pdf"
            multiple
            hidden
            onChange={(e) => {
              const chosen = Array.from(e.target.files ?? [])
              e.target.value = ''
              onFiles(chosen)
            }}
          />
        </div>
      }
    >
      {hasCamera ? 'Scan one' : 'Upload a photo or PDF, or drop it anywhere,'} and the shop, items and total are filled in for you. Or start
      with an empty one.
    </EmptyState>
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
