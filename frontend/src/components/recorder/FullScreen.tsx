import { Square } from 'lucide-react'
import { useState } from 'react'
import { useGiveBack } from '../../lib/giveBack'
import { useKeepFocus } from '../../lib/keepFocus'
import type { Recording } from './useRecorder'

/** Just the recording, filling the screen: for a voice memo. */
export default function FullScreen({ recording, saveLabel, hint }: { recording: Recording; saveLabel: string; hint: string }) {
  const { state, slowPermission, silent, levels, time, stop } = recording
  const [panel, setPanel] = useState<HTMLElement | null>(null)
  useGiveBack(panel)
  useKeepFocus(panel)
  return (
    <div
      ref={setPanel}
      role="dialog"
      aria-modal
      aria-label="Voice memo"
      className="fixed inset-0 z-[61] flex animate-fade flex-col items-center justify-center bg-bg px-6 pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)]"
    >
      <button
        onClick={() => stop(false)}
        className="absolute top-[calc(1rem+env(safe-area-inset-top))] left-[calc(1rem+env(safe-area-inset-left))] rounded-full px-3 py-1.5 text-sm text-muted transition hover:bg-raised hover:text-ink"
      >
        Cancel
      </button>
      {state === 'starting' ? (
        <p className="text-sm text-muted">{slowPermission ? 'Allow the microphone to start recording' : 'Getting ready…'}</p>
      ) : (
        <>
          <p className="font-mono text-sm text-muted tabular-nums">{time}</p>
          <div className="mt-8 flex h-20 w-full max-w-sm items-center justify-center gap-[3px]">
            {levels.map((l, i) => (
              <span
                key={i}
                className="w-[3px] rounded-full bg-accent/60 transition-[height] duration-200 ease-out"
                style={{ height: `${l * 100}%` }}
              />
            ))}
          </div>
          {silent && <p className="mt-4 max-w-xs text-center text-xs text-muted">No sound is coming in yet.</p>}
        </>
      )}
      <button
        onClick={() => stop(true)}
        disabled={state !== 'recording'}
        aria-label={saveLabel}
        className="relative mt-14 grid size-24 place-items-center rounded-full transition active:scale-95 disabled:opacity-40"
      >
        {state === 'recording' && <span className="pulse-ring absolute inset-0 rounded-full bg-danger/30" />}
        <span className="relative grid size-24 place-items-center rounded-full bg-danger text-white shadow-lift">
          <Square size={26} className="fill-current" />
        </span>
      </button>
      <p className="mt-5 text-sm text-muted">Tap to finish. {hint}</p>
    </div>
  )
}
