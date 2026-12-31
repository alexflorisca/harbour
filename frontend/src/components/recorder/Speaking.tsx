import { ArrowUp, Loader2, Square } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { api } from '../../api'
import { newId } from '../../lib/newId'
import { useLatest } from '../../lib/useLatest'
import { useListening } from './useListening'
import { useRecorder } from './useRecorder'

/** Takes the place of a text box (Ask's question, a journal entry) while someone speaks, showing the words as they are
 * heard. Stop gives them to `onHeard` to check or change; the send button gives them to be sent straight away. */
export default function Speaking({
  before,
  canSend,
  sendLabel,
  large,
  onWords,
  onHeard,
  onCancel,
}: {
  /** What was already typed, which the spoken words follow. */
  before: string
  canSend: boolean
  /** What the send button does: "Ask". */
  sendLabel: string
  /** For a sheet of its own: bigger buttons, and Enter sends. */
  large?: boolean
  /** Called with the words so far, for keeping them in case the page is left. */
  onWords?: (text: string) => void
  onHeard: (text: string, send: boolean) => void
  onCancel: () => void
}) {
  const { live, progress, finish } = useListening({ planning: false })
  const [finishing, setFinishing] = useState(false)
  const send = useRef(false)
  const shown = useRef(true)
  // The page may have changed while the last words were worked out, so use its latest callback.
  const heard = useRef(onHeard)
  heard.current = onHeard

  const words = useLatest(onWords)
  useEffect(() => {
    if (live.text) words.current?.(live.text)
  }, [live.text, words])

  useEffect(() => {
    shown.current = true
    api.voiceWarm(false).catch(() => undefined)
    return () => {
      shown.current = false
    }
  }, [])

  const save = async (file: File) => {
    setFinishing(true)
    try {
      // If the server lost track of the recording, send it once more as a new one.
      const { text } = await finish(file).catch(() => api.voiceListen(newId(), file, { final: true, planning: false }))
      if (!shown.current) return
      if (!text) toast.error('Didn’t catch that', { description: 'Nothing was heard. Try again, a little closer to the microphone.' })
      heard.current(text, send.current && !!text)
    } catch (e) {
      if (!shown.current) return
      toast.error('Couldn’t write down what you said', { description: (e as Error).message })
      // What was heard while speaking is better than nothing.
      if (live.text) heard.current(live.text, false)
      else onCancel()
    }
  }

  const text = [before, live.text].filter(Boolean).join(' ')
  if (finishing) {
    return (
      <>
        <Words text={text} waiting="Writing it down…" large={large} />
        <span role="status" aria-label="Writing it down" className={`grid ${large ? 'size-10' : 'size-8'} shrink-0 place-items-center text-muted`}>
          <Loader2 size={15} className="animate-spin" />
        </span>
      </>
    )
  }
  return (
    <Recording
      text={text}
      canSend={canSend}
      sendLabel={sendLabel}
      large={large}
      onProgress={progress}
      onSave={save}
      onCancel={onCancel}
      onSend={() => {
        send.current = true
      }}
    />
  )
}

/** Its own component so that the microphone is let go as soon as the recording stops. */
function Recording({
  text,
  canSend,
  sendLabel,
  large,
  onProgress,
  onSave,
  onCancel,
  onSend,
}: {
  text: string
  canSend: boolean
  sendLabel: string
  large?: boolean
  onProgress: (soFar: File) => void
  onSave: (file: File) => void
  onCancel: () => void
  onSend: () => void
}) {
  const { state, error, slowPermission, silent, levels, stop } = useRecorder({
    inline: true,
    onProgress,
    onSave,
    onClose: (kept) => !kept && onCancel(),
  })

  useEffect(() => {
    if (state !== 'error') return
    toast.error('Couldn’t record', { description: error })
    onCancel()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state])

  const sendButton = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (large && state === 'recording') sendButton.current?.focus({ preventScroll: true })
  }, [large, state])
  const size = large ? 'size-10' : 'size-8'

  const starting = slowPermission ? 'Allow the microphone when your browser asks' : 'Waiting for the microphone…'
  const listening = silent ? 'No sound is coming in. Is the microphone muted?' : 'Listening…'
  return (
    <>
      <Words text={text} waiting={state === 'recording' ? listening : starting} large={large} />
      <span className="flex h-8 shrink-0 items-center gap-[3px]" aria-hidden>
        {levels.slice(-5).map((l, i) => (
          <span key={i} className="w-[3px] rounded-full bg-accent transition-[height] duration-75" style={{ height: `${20 + l * 50}%` }} />
        ))}
      </span>
      <button
        type="button"
        onClick={() => stop(state === 'recording')}
        aria-label="Stop"
        title="Stop and check the words (Esc to cancel)"
        className={`grid ${size} shrink-0 place-items-center rounded-full bg-danger text-white transition`}
      >
        <Square size={11} className="fill-current" />
      </button>
      <button
        ref={sendButton}
        type="button"
        onClick={() => {
          onSend()
          stop(true)
        }}
        disabled={state !== 'recording' || !canSend}
        aria-label={sendLabel}
        className={`press btn-accent grid ${size} shrink-0 place-items-center rounded-full bg-accent text-white disabled:opacity-40`}
      >
        <ArrowUp size={16} />
      </button>
    </>
  )
}

function Words({ text, waiting, large }: { text: string; waiting: string; large?: boolean }) {
  const end = useRef<HTMLParagraphElement>(null)
  // The latest words matter most, so a long question shows its end.
  useEffect(() => {
    end.current?.scrollTo({ top: end.current.scrollHeight })
  }, [text])
  return (
    <p
      ref={end}
      aria-live="polite"
      className={`max-h-40 min-w-0 flex-1 overflow-y-auto ${large ? 'py-2' : 'py-1'} text-[0.9375rem] break-words ${text ? '' : 'text-faint'}`}
    >
      {text || waiting}
    </p>
  )
}
