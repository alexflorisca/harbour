import clsx from 'clsx'
import { ChevronDown, Plus, ScanLine, Upload } from 'lucide-react'
import { useRef, useState, type CSSProperties } from 'react'
import { createPortal } from 'react-dom'
import { keys } from '../../lib/keys'
import type { Add, Adds } from '../../lib/adds'
import { tabStops, useKeepFocus } from '../../lib/keepFocus'
import { useHasCamera } from '../../lib/useHasCamera'
import { useEscape } from '../../lib/useKeydown'

/** New note, or what a new note is on this page, with everything else that can be added in a menu beside it. */
export function AddButton({ onNewNote, label, adds }: { onNewNote: () => void; label: string; adds: Adds }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="relative flex">
      <button
        onClick={onNewNote}
        className="flex flex-1 items-center gap-2 rounded-l-lg btn-accent bg-accent px-3 py-2 text-sm font-medium text-white transition"
      >
        <Plus size={16} /> {label}
      </button>
      <button
        onClick={() => setOpen((o) => !o)}
        className="rounded-r-lg border-l border-white/20 btn-accent bg-accent px-2 text-white transition"
        aria-label="More ways to add"
        aria-haspopup="menu"
        aria-expanded={open}
      >
        <ChevronDown size={16} />
      </button>
      <Menu adds={adds} open={open} onClose={() => setOpen(false)} className="absolute top-full right-0 left-0 z-20 mt-1 origin-top" />
    </div>
  )
}

/** The narrow sidebar's +, which opens the same menu beside it. */
export function RailAddButton({ adds }: { adds: Adds }) {
  const button = useRef<HTMLButtonElement>(null)
  const [at, setAt] = useState<{ top: number; left: number } | null>(null)
  const show = () => {
    const { top, right } = button.current!.getBoundingClientRect()
    setAt({ top, left: right + 14 })
  }
  return (
    <>
      <button
        ref={button}
        onClick={() => (at ? setAt(null) : show())}
        title="New"
        aria-label="New"
        aria-haspopup="menu"
        aria-expanded={!!at}
        className="press grid size-9 place-items-center rounded-lg btn-accent bg-accent text-white"
      >
        <Plus size={17} />
      </button>
      {/* Outside the sidebar, which cuts off what's wider than its icons. */}
      {createPortal(
        <Menu
          adds={adds}
          open={!!at}
          onClose={() => setAt(null)}
          className="fixed z-50 w-64 origin-top-left overflow-y-auto"
          style={{ ...at, maxHeight: `calc(100dvh - ${at?.top ?? 0}px - 0.5rem - env(safe-area-inset-bottom))` }}
        />,
        document.body,
      )}
    </>
  )
}

function Menu({
  adds,
  open,
  onClose,
  className,
  style,
}: {
  adds: Adds
  open: boolean
  onClose: () => void
  className: string
  style?: CSSProperties
}) {
  const files = useRef<HTMLInputElement>(null)
  const hasCamera = useHasCamera()
  const [box, setBox] = useState<HTMLElement | null>(null)
  useEscape(onClose, open)
  useKeepFocus(box, open, true)
  const onKey = (e: React.KeyboardEvent) => {
    const by = { ArrowDown: 1, ArrowUp: -1 }[e.key]
    if (!by || !box) return
    e.preventDefault()
    e.stopPropagation()
    const rows = tabStops(box)
    const at = rows.indexOf(document.activeElement as HTMLElement)
    rows.at(at < 0 && by < 0 ? -1 : (at + by) % rows.length)?.focus()
  }
  const row = (a: Add) => (
    <button
      key={a.label}
      role="menuitem"
      onClick={() => {
        onClose()
        a.run()
      }}
      className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-sm text-ink hover:bg-raised"
    >
      <a.icon size={15} className="shrink-0 text-muted" />
      {a.label}
      {a.keys && <kbd className="ml-auto text-2xs text-faint touch:hidden">{keys(a.keys)}</kbd>}
    </button>
  )
  return (
    <>
      {open && (
        <>
          <div className={clsx('fixed inset-0', style ? 'z-40' : 'z-10')} onClick={onClose} />
          <div
            ref={setBox}
            role="menu"
            aria-label="New"
            onKeyDown={onKey}
            className={clsx('animate-pop popover p-1 outline-none', className)}
            style={style}
          >
            {adds.main.map(row)}
            <hr className="mx-2.5 my-1 border-line" />
            {/* In a tablet's browser the file picker offers the camera as well as saved photos and files. In the apps the
                floating + has those. */}
            {hasCamera
              ? row({ icon: ScanLine, label: 'Scan', run: adds.onScan ?? (() => files.current?.click()) })
              : row({ icon: Upload, label: 'Upload', run: () => files.current?.click() })}
            {adds.more.length > 0 && <hr className="mx-2.5 my-1 border-line" />}
            {adds.more.map(row)}
          </div>
        </>
      )}
      <input
        ref={files}
        type="file"
        multiple
        hidden
        onChange={(e) => {
          const chosen = Array.from(e.target.files ?? [])
          e.target.value = ''
          adds.onFiles(chosen)
        }}
      />
    </>
  )
}
