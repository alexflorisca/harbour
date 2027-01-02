import clsx from 'clsx'
import { Camera, ChevronUp, FolderOpen, Image, Loader2, Plus, type LucideIcon } from 'lucide-react'
import { useRef, useState } from 'react'
import type { AddHere } from '../lib/addHere'
import type { Add, Adds } from '../lib/adds'
import * as haptics from '../lib/haptics'
import { useHasCamera } from '../lib/useHasCamera'
import { useKeepFocus } from '../lib/keepFocus'
import { useTyping } from '../lib/useTyping'
import { useSheetSwipe } from '../lib/useSheetSwipe'
import { useEscape } from '../lib/useKeydown'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  busy: boolean
  adds: Adds
  /** What this page adds. With it the + does that at once, and the arrow beside it opens the sheet. */
  here?: AddHere
}

/** The phone's way to add things: a floating button for what this page is about, and a bottom sheet with the rest. */
export default function AddMenu({ open, onOpenChange, busy, adds, here }: Props) {
  const close = () => onOpenChange(false)
  const [panel, setPanel] = useState<HTMLElement | null>(null)
  const [scrim, setScrim] = useState<HTMLElement | null>(null)
  useSheetSwipe(panel, scrim, open, close)
  useEscape(close, open)
  useKeepFocus(panel, open, true)
  const camera = useRef<HTMLInputElement>(null)
  const photos = useRef<HTMLInputElement>(null)
  const files = useRef<HTMLInputElement>(null)
  const pick = (fn: () => void) => () => {
    close()
    fn()
  }
  const show = () => {
    haptics.press()
    onOpenChange(true)
  }
  // It would sit just above the keyboard, where it gets pressed instead of what saves the words.
  const typing = useTyping()
  const hasCamera = useHasCamera()
  const scanOrUpload = hasCamera ? 'Scan' : 'Upload'
  const plus = busy ? <Loader2 size={20} className="animate-spin" /> : <Plus size={here ? 20 : 22} />

  return (
    <>
      <div
        key={here?.label ?? ''}
        data-add-button={here ? 'wide' : ''}
        className={clsx(
          'fixed right-[calc(1rem+env(safe-area-inset-right))] bottom-[calc(1rem+env(safe-area-inset-bottom))] z-30 h-11 animate-fade rounded-full btn-accent bg-accent text-white shadow-lift',
          typing ? 'hidden' : 'flex',
        )}
      >
        {here ? (
          <>
            <button
              onClick={() => {
                haptics.press()
                here.run()
              }}
              disabled={busy}
              aria-label={`New ${here.label.toLowerCase()}`}
              className="flex items-center rounded-l-full px-3 text-[0.9375rem] font-medium transition active:scale-95 disabled:opacity-70"
            >
              {plus}
              <span className="add-folds">
                <span className="add-folds-inside pl-1.5">{here.label}</span>
              </span>
            </button>
            <span className="add-folds">
              <span className="add-folds-inside flex">
                <span className="my-[11px] w-px bg-white/25" />
                <button
                  onClick={show}
                  disabled={busy}
                  aria-label="Add something else"
                  aria-expanded={open}
                  className="grid w-9 place-items-center rounded-r-full pr-1 transition active:scale-90 disabled:opacity-70"
                >
                  <ChevronUp size={18} />
                </button>
              </span>
            </span>
          </>
        ) : (
          <button
            onClick={show}
            disabled={busy}
            aria-label="New"
            aria-expanded={open}
            className="grid size-11 place-items-center rounded-full transition active:scale-90 disabled:opacity-70"
          >
            {plus}
          </button>
        )}
      </div>

      <div
        ref={setScrim}
        className={clsx('fixed inset-0 z-40 scrim transition-opacity duration-500', open ? 'opacity-100' : 'pointer-events-none opacity-0')}
        onClick={close}
      />
      <div
        ref={setPanel}
        role="dialog"
        aria-modal={open || undefined}
        aria-label="New"
        inert={!open}
        className={clsx(
          'fixed inset-x-0 bottom-0 z-50 mx-auto max-h-dvh max-w-xl overflow-y-auto rounded-t-3xl bg-panel px-4 pt-2 pb-[calc(0.75rem+env(safe-area-inset-bottom))] transition-[translate,box-shadow] duration-500 ease-sheet',
          open ? 'translate-y-0 shadow-float' : 'translate-y-full',
        )}
      >
        <div className="mx-auto mb-4 h-[5px] w-9 rounded-full bg-line" />
        <div className="grid auto-cols-fr grid-flow-col gap-2.5">
          {adds.main.map((a) => (
            <Tile key={a.label} add={a} onClick={pick(a.run)} />
          ))}
        </div>

        <section aria-label={scanOrUpload} className="mt-4 rounded-2xl bg-raised p-3.5">
          <h2 className="section-title">{scanOrUpload}</h2>
          <p className="text-[0.8125rem] text-muted">Letters, receipts, recordings, to-do lists</p>
          <div className="mt-3 grid auto-cols-fr grid-flow-col gap-2">
            {hasCamera && (
              <Source icon={Camera} label="Camera" onClick={adds.onScan ? pick(adds.onScan) : () => camera.current?.click()} />
            )}
            <Source icon={Image} label="Photos" onClick={() => photos.current?.click()} />
            <Source icon={FolderOpen} label="Files" onClick={() => files.current?.click()} />
          </div>
        </section>

        {adds.more.length > 0 && (
          <div className="mt-2 flex flex-wrap justify-around">
            {adds.more.map((a) => (
              <button
                key={a.label}
                onClick={pick(a.run)}
                className="press flex h-12 items-center gap-2 rounded-xl px-4 text-sm font-medium text-muted active:bg-raised"
              >
                <a.icon size={18} /> {a.label}
              </button>
            ))}
          </div>
        )}

        {[
          { ref: camera, accept: 'image/*', capture: 'environment' as const, multiple: false },
          { ref: photos, accept: 'image/*,.heic,.heif', multiple: true },
          { ref: files, multiple: true },
        ].map((props, i) => (
          <input
            key={i}
            {...props}
            type="file"
            hidden
            onChange={(e) => {
              const chosen = Array.from(e.target.files ?? [])
              e.target.value = ''
              close()
              adds.onFiles(chosen)
            }}
          />
        ))}
      </div>
    </>
  )
}

function Tile({ add, onClick }: { add: Add; onClick: () => void }) {
  return (
    <button onClick={onClick} className="press min-w-0 text-center text-[0.8125rem] font-medium">
      <span
        className={clsx(
          'mb-1.5 grid h-[4.25rem] place-items-center rounded-2xl',
          add.strong ? 'btn-accent bg-accent text-white' : 'bg-accent-soft text-accent',
        )}
      >
        <add.icon size={24} strokeWidth={1.75} />
      </span>
      <span className="block truncate">{add.label}</span>
    </button>
  )
}

function Source({ icon: Icon, label, onClick }: { icon: LucideIcon; label: string; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className="press flex min-h-11 min-w-0 flex-wrap items-center justify-center gap-x-2 rounded-xl bg-panel px-1 py-1.5 text-sm font-medium"
    >
      <Icon size={18} className="shrink-0 text-accent" /> {label}
    </button>
  )
}
