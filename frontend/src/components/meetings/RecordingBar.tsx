import { useQueryClient } from '@tanstack/react-query'
import { Square, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api } from '../../api'
import { mac, macCall } from '../../lib/meetings'
import { watchLevel, type Session, download, warnBeforeLeaving } from './recording'
import { audioFile, newRecorder } from '../../lib/recording'

/** The recording under way: how long, a level, and stop. Stays put while moving around the app. */
export function RecordingBar({ session, onDone }: { session: Session; onDone: () => void }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [elapsed, setElapsed] = useState(0)
  const [level, setLevel] = useState(0)
  const [state, setState] = useState<'recording' | 'saving'>('recording')
  const [discarding, setDiscarding] = useState(false)
  const recorder = useRef<MediaRecorder | null>(null)
  const chunks = useRef<Blob[]>([])
  const keep = useRef(false)
  const micStarted = useRef(0)

  const file = () => audioFile(chunks.current, session.note.title || 'Meeting', recorder.current?.mimeType)

  const save = async () => {
    setState('saving')
    // Until it's sent or downloaded, which may be after this bar has gone.
    const safe = warnBeforeLeaving()
    const recording = file()
    let offset = 0
    if (session.macCall) {
      // The Mac app sends the call's sound first, so it's there to join the recording.
      mac?.postMessage({ type: 'callStop', item: session.note.id, keep: true })
      try {
        const sent = await macCall(session.note.id, (s) => s === 'uploaded', 10 * 60_000)
        if (sent.startedAt) offset = (sent.startedAt - micStarted.current) / 1000
      } catch (e) {
        toast('The call’s sound didn’t upload', { description: `${(e as Error).message} The microphone recording is still used.` })
      }
    }
    const send = async (): Promise<void> => {
      try {
        const done = await api.meetingRecording(session.note.id, recording, offset)
        safe()
        qc.setQueryData(['item', done.id], done)
        qc.invalidateQueries({ queryKey: ['items'] })
        qc.invalidateQueries({ queryKey: ['meetings'] })
        toast.success('Writing up the meeting', {
          description: 'The conversation and summary will appear in the note.',
          action: { label: 'Open', onClick: () => navigate(`/?item=${done.id}`) },
        })
        onDone()
      } catch (e) {
        // The recording has no other copy: keep it on hand until it's sent or saved.
        toast.error('The recording didn’t upload', {
          description: (e as Error).message,
          duration: Infinity,
          dismissible: false,
          action: { label: 'Retry', onClick: () => void send() },
          cancel: {
            label: 'Download',
            onClick: () => {
              download(recording)
              safe()
            },
          },
        })
        onDone()
      }
    }
    await send()
  }

  useEffect(() => {
    const rec = newRecorder(session.recorded)
    recorder.current = rec
    rec.ondataavailable = (e) => e.data.size && chunks.current.push(e.data)
    rec.onstop = () => {
      session.streams.forEach((s) => s.getTracks().forEach((t) => t.stop()))
      session.context?.close().catch(() => undefined)
      if (keep.current && chunks.current.length) void save()
      else onDone()
    }
    rec.start(1000)
    const started = Date.now()
    micStarted.current = started
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 500)

    // A small level, so it's plain the microphone is hearing something.
    const stopLevel = watchLevel(session.recorded, setLevel)
    const stopWarning = warnBeforeLeaving()
    return () => {
      clearInterval(timer)
      stopLevel()
      stopWarning()
      if (rec.state !== 'inactive') {
        rec.onstop = null
        rec.stop()
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const stop = (save: boolean) => {
    keep.current = save
    if (!save && session.macCall) mac?.postMessage({ type: 'callStop', item: session.note.id, keep: false })
    if (recorder.current?.state !== 'inactive') recorder.current?.stop()
  }

  const mm = String(Math.floor(elapsed / 60)).padStart(2, '0')
  const ss = String(elapsed % 60).padStart(2, '0')
  const hh = Math.floor(elapsed / 3600)
  return (
    <div
      role="status"
      aria-label="Recording the meeting"
      data-recording-bar
      className="animate-pop fixed bottom-[calc(1rem+env(safe-area-inset-bottom))] left-1/2 z-50 flex max-w-[calc(100vw-2rem)] -translate-x-1/2 items-center gap-3 rounded-full bg-panel py-2 pr-2 pl-4 shadow-float"
    >
      <span className="relative grid size-3 shrink-0 place-items-center">
        {state === 'recording' && <span className="pulse-ring absolute inset-0 rounded-full bg-danger/40" />}
        <span className="relative size-2.5 rounded-full bg-danger" />
      </span>
      <button
        onClick={() => navigate(`/?item=${session.note.id}`)}
        className="min-w-0 truncate text-left text-sm font-medium hover:text-accent"
        title="Open the meeting’s note"
      >
        {session.note.title}
      </button>
      <span className="shrink-0 font-mono text-sm text-muted tabular-nums">
        {hh ? `${hh}:${String(Math.floor(elapsed / 60) % 60).padStart(2, '0')}` : mm}:{ss}
      </span>
      <span aria-hidden className="h-4 w-1 shrink-0 overflow-hidden rounded-full bg-line">
        <span
          className="block w-full rounded-full bg-accent transition-[height]"
          style={{ height: `${level * 100}%`, marginTop: `${(1 - level) * 100}%` }}
        />
      </span>
      {state === 'saving' ? (
        <span className="shrink-0 px-2 text-sm text-muted">Uploading…</span>
      ) : discarding ? (
        <>
          <button
            onClick={() => stop(false)}
            className="shrink-0 rounded-full px-3 py-1.5 text-sm font-medium text-danger hover:bg-danger-soft"
          >
            Discard
          </button>
          <button onClick={() => setDiscarding(false)} className="shrink-0 rounded-full px-3 py-1.5 text-sm text-muted hover:bg-raised">
            Keep
          </button>
        </>
      ) : (
        <>
          <button
            onClick={() => setDiscarding(true)}
            aria-label="Discard the recording"
            className="tap shrink-0 rounded-full p-1.5 text-faint hover:bg-raised hover:text-ink"
          >
            <X size={16} />
          </button>
          <button
            onClick={() => stop(true)}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-ink px-3.5 py-1.5 text-sm font-medium text-panel hover:opacity-90"
          >
            <Square size={11} className="fill-current" /> Stop
          </button>
        </>
      )}
      {session.withCall && <span className="sr-only">Recording the call’s sound too</span>}
    </div>
  )
}
