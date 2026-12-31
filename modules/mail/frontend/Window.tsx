import clsx from 'clsx'
import { Maximize2, Minimize2, Minus, X } from 'lucide-react'
import { useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useKeepFocus } from '@/lib/keepFocus'
import { useIsMobile } from '@/lib/useIsMobile'
import { useEscape } from '@/lib/useKeydown'

export function Window({
  title,
  status,
  phoneAction,
  onClose,
  onSend,
  onFiles,
  children,
}: {
  title: string
  status?: ReactNode
  phoneAction?: ReactNode
  onClose: () => void
  onSend?: () => void
  onFiles?: (files: File[]) => void
  children: ReactNode
}) {
  const phone = useIsMobile()
  const [size, setSize] = useState<'window' | 'folded' | 'big'>('window')
  const [over, setOver] = useState(false)
  const depth = useRef(0)
  const folded = !phone && size === 'folded'
  const big = !phone && size === 'big'
  const hasFiles = (e: React.DragEvent) => !!onFiles && e.dataTransfer.types.includes('Files')
  // Beside the page, where the focus may be.
  useEscape(onClose, !folded)
  const [panel, setPanel] = useState<HTMLElement | null>(null)
  useKeepFocus(panel, phone || big)
  return createPortal(
    <>
      {big && <div className="scrim animate-fade fixed inset-0 z-[61]" onMouseDown={() => setSize('window')} />}
      <div
        ref={setPanel}
        role="dialog"
        aria-label={title}
        aria-modal={phone || big || undefined}
        onKeyDown={(e) => {
          if (e.key === 'Escape' && !e.defaultPrevented) {
            e.stopPropagation()
            onClose()
          } else if ((e.metaKey || e.ctrlKey) && e.key === 'Enter' && onSend) {
            e.preventDefault()
            onSend()
          }
        }}
        // Files dropped here are attached, rather than added to Harbour as elsewhere in the app.
        onDragEnter={(e) => {
          e.stopPropagation()
          if (hasFiles(e)) setOver(++depth.current > 0)
        }}
        onDragLeave={(e) => {
          e.stopPropagation()
          if (hasFiles(e)) setOver(--depth.current > 0)
        }}
        onDragOver={(e) => hasFiles(e) && e.preventDefault()}
        onDrop={(e) => {
          e.stopPropagation()
          depth.current = 0
          setOver(false)
          if (!hasFiles(e)) return
          e.preventDefault()
          onFiles?.([...e.dataTransfer.files])
        }}
        className={clsx(
          'fixed z-[62] flex flex-col overflow-hidden bg-panel shadow-float',
          phone
            ? 'inset-0 h-dvh animate-sheet pt-[env(safe-area-inset-top)] pr-[env(safe-area-inset-right)] pl-[env(safe-area-inset-left)]'
            : big
              ? 'inset-x-0 top-[7vh] mx-auto h-[86vh] w-[min(56rem,calc(100vw-4rem))] rounded-2xl'
              : clsx(
                  'right-[calc(1.5rem+env(safe-area-inset-right))] bottom-0 rounded-t-2xl ring-1 ring-line/60',
                  folded ? 'w-72' : 'h-[min(36rem,calc(100vh-4rem))] w-[34rem] animate-enter',
                ),
        )}
      >
        <div className={clsx('flex shrink-0 items-center gap-1 py-2 pr-2 pl-4', phone ? 'pl-2' : 'bg-raised')}>
          {phone && (
            <HeadButton label="Close and keep as a draft" onClick={onClose}>
              <X size={18} />
            </HeadButton>
          )}
          <button
            type="button"
            tabIndex={-1}
            aria-hidden
            disabled={phone || big}
            onClick={() => setSize(folded ? 'window' : 'folded')}
            className="min-w-0 flex-1 truncate py-1 text-left text-sm font-semibold"
          >
            {title}
          </button>
          {!folded && <span className="shrink-0 px-2 text-xs text-faint">{status}</span>}
          {phone ? (
            phoneAction
          ) : (
            <>
              {!big && (
                <HeadButton label={folded ? 'Open' : 'Fold away'} onClick={() => setSize(folded ? 'window' : 'folded')}>
                  <Minus size={15} />
                </HeadButton>
              )}
              <HeadButton label={big ? 'Smaller window' : 'Bigger window'} onClick={() => setSize(big ? 'window' : 'big')}>
                {big ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
              </HeadButton>
              <HeadButton label="Close and keep as a draft" onClick={onClose}>
                <X size={16} />
              </HeadButton>
            </>
          )}
        </div>
        {/* Folded away it stays mounted, so nothing typed or undone is lost. */}
        <div className={clsx('min-h-0 flex-1 flex-col', folded ? 'hidden' : 'flex')}>{children}</div>
        {over && (
          <div className="pointer-events-none absolute inset-2 grid animate-fade place-items-center rounded-2xl border-2 border-dashed border-accent bg-accent-soft/80 text-sm font-medium text-accent backdrop-blur-sm">
            Drop to attach
          </div>
        )}
      </div>
    </>,
    document.body,
  )
}

function HeadButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className="press grid size-8 shrink-0 place-items-center rounded-full text-muted transition hover:bg-panel hover:text-ink"
    >
      {children}
    </button>
  )
}
