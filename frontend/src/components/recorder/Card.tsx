import { createPortal } from 'react-dom'
import { sheetHost } from '../../lib/leaving'
import { AlertTriangle, Mic, MicOff, Square, X } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useGiveBack } from '../../lib/giveBack'
import { useKeepFocus } from '../../lib/keepFocus'
import type { Recording } from './useRecorder'

/** The recording in a card over the page, or why it couldn't start. `children` show under the level meter. */
export default function Card({
  recording,
  saveLabel,
  hint,
  children,
}: {
  recording: Recording
  saveLabel: string
  hint: string
  children?: ReactNode
}) {
  const { state, error, slowPermission, silent, device, levels, time, stop } = recording
  const [panel, setPanel] = useState<HTMLElement | null>(null)
  useGiveBack(panel)
  useKeepFocus(panel)
  return createPortal(
    <div className="animate-fade fixed inset-0 z-[61] flex items-end justify-center scrim sm:items-center">
      <div
        ref={setPanel}
        role="dialog"
        aria-modal
        aria-label="Recording"
        className="max-sm:animate-sheet sm:animate-pop w-full rounded-t-3xl border border-line bg-panel p-6 pb-[calc(1.5rem+env(safe-area-inset-bottom))] text-center shadow-float sm:w-[400px] sm:rounded-3xl sm:pb-6"
      >
        <div className="flex justify-end">
          <button
            onClick={() => stop(false)}
            className="press -mt-2 -mr-2 grid size-10 place-items-center rounded-full text-muted hover:bg-raised hover:text-ink md:size-8"
            aria-label="Cancel"
          >
            <X className="size-5 md:size-4" />
          </button>
        </div>
        {state === 'error' ? (
          <div className="pb-4">
            <span className="mx-auto grid size-14 place-items-center rounded-full bg-danger-soft text-danger">
              <MicOff size={24} />
            </span>
            <p className="mt-4 text-sm leading-relaxed text-ink">{error}</p>
            <button onClick={() => stop(false)} className="btn-outline mt-5">
              Close
            </button>
          </div>
        ) : (
          <>
            <div className="relative mx-auto grid size-20 place-items-center">
              {state === 'recording' && <span className="pulse-ring absolute inset-0 rounded-full bg-danger/40" />}
              <span
                className={`relative grid size-16 place-items-center rounded-full text-white ${state === 'recording' ? 'bg-danger' : 'bg-faint'}`}
              >
                <Mic size={26} />
              </span>
            </div>
            {state === 'starting' ? (
              <div className="mt-5 space-y-2">
                <p className="text-sm font-medium">Waiting for the microphone…</p>
                {slowPermission && (
                  <p className="text-xs leading-relaxed text-muted">
                    Your browser should be asking for microphone access, usually in a prompt near the address bar. Choose Allow to start
                    recording.
                  </p>
                )}
              </div>
            ) : (
              <>
                <div className="mt-5 font-mono text-3xl font-medium tabular-nums">{time}</div>
                <div className="mt-5 flex h-12 items-center justify-center gap-[3px]">
                  {levels.map((l, i) => (
                    <span
                      key={i}
                      className="w-[4px] rounded-full bg-accent transition-[height] duration-75"
                      style={{ height: `${l * 100}%` }}
                    />
                  ))}
                </div>
                {device && <p className="mt-2 truncate text-2xs text-faint">Recording from {device}</p>}
                {children}
                {silent && (
                  <p className="mt-3 flex items-start gap-1.5 rounded-xl bg-accent-soft px-3 py-2 text-left text-xs text-ink">
                    <AlertTriangle size={13} className="mt-0.5 shrink-0" />
                    No sound is coming in. Check the input in System Settings → Sound, or that the microphone isn’t muted.
                  </p>
                )}
              </>
            )}
            <button
              onClick={() => stop(true)}
              disabled={state !== 'recording'}
              className="press mt-6 inline-flex items-center gap-2 rounded-full bg-ink px-6 py-3.5 text-base font-medium text-panel transition hover:opacity-90 disabled:opacity-40 sm:px-5 sm:py-2.5 sm:text-sm"
            >
              <Square size={13} className="fill-current" /> {saveLabel}
            </button>
            <p className="mt-3 text-xs text-faint">
              {hint}
              <span className="hidden sm:inline"> Esc to cancel.</span>
            </p>
          </>
        )}
      </div>
    </div>,
    sheetHost(),
  )
}
