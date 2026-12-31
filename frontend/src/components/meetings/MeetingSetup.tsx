import { useQueryClient } from '@tanstack/react-query'
import { Mic, MonitorSpeaker, Upload } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api, ApiError, type CalendarEvent, type Item } from '../../api'
import { canRecordCall, mac } from '../../lib/meetings'
import { describeError } from '../../lib/recording'
import SheetHeader from '../SheetHeader'
import Sheet from '../Sheet'
import { macRecordsCall, micAndCall, shareCall, type Session } from './recording'

/** What to call the meeting, whether to record the call's sound too, then start; or pick a recording to write up.
 * With `now` it starts by itself, and asks only if that didn't work, such as when no window was chosen to share. */
export function MeetingSetup({
  event,
  now,
  byItself = false,
  onClose,
  onStarted,
}: {
  event: CalendarEvent | null
  now: boolean
  byItself?: boolean
  onClose: () => void
  onStarted: (s: Session) => void
}) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [title, setTitle] = useState(event?.title ?? '')
  const [withCall, setWithCall] = useState(() => canRecordCall && (!!event?.call_url || localStorage.getItem('meeting-call') === '1'))
  const [busy, setBusy] = useState(now)
  const [error, setError] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)

  // Trying again after something went wrong goes on in the same note, rather than leaving an empty one behind.
  const made = useRef<{ note: Item; title: string } | null>(null)
  const makeNote = async () => {
    if (made.current) {
      const name = title.trim()
      if (name && name !== made.current.title) made.current = { note: await api.update(made.current.note.id, { title: name }), title: name }
      return made.current.note
    }
    const note = await api.newMeeting({ title: title.trim(), event, by_itself: byItself })
    made.current = { note, title: title.trim() }
    qc.setQueryData(['item', note.id], note)
    qc.invalidateQueries({ queryKey: ['items'] })
    qc.invalidateQueries({ queryKey: ['meetings'] })
    navigate(`/?${new URLSearchParams({ item: note.id })}`)
    return note
  }

  const start = async () => {
    setBusy(true)
    setError('')
    const streams: MediaStream[] = []
    try {
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined')
        throw new Error('Recording needs a secure page: open Harbour over HTTPS or at localhost.')
      let call: MediaStream | null = null
      if (withCall && !mac) {
        // Asked first, while the click still counts as the person's: browsers only share a screen on a click.
        call = await shareCall(streams)
      }
      const mic = await navigator.mediaDevices.getUserMedia({ audio: true })
      streams.push(mic)
      let recorded = mic
      let context: AudioContext | null = null
      if (call) {
        const both = await micAndCall(mic, call)
        context = both.context
        recorded = both.recorded
      }
      localStorage.setItem('meeting-call', withCall ? '1' : '0')
      const note = await makeNote()
      let macCalling = false
      if (withCall && mac) {
        macCalling = await macRecordsCall(note.id)
      }
      onStarted({ note, streams, recorded, context, withCall: !!call || macCalling, macCall: macCalling })
    } catch (e) {
      streams.forEach((s) => s.getTracks().forEach((t) => t.stop()))
      setBusy(false)
      // Another Mac was quicker.
      if (byItself && e instanceof ApiError && e.status === 409) return onClose()
      // Choosing Cancel in the screen picker isn't an error.
      if (e instanceof Error && e.name === 'NotAllowedError' && withCall && !streams.length) return
      setError(describeError(e))
    }
  }

  const began = useRef(false)
  const startRef = useRef(start)
  startRef.current = start
  useEffect(() => {
    if (!now || began.current) return
    began.current = true
    void startRef.current()
  }, [now])

  const fromFile = async (file: File) => {
    setBusy(true)
    setError('')
    try {
      const note = await makeNote()
      const done = await api.meetingRecording(note.id, file)
      qc.setQueryData(['item', note.id], done)
      toast.success('Writing up the meeting', { description: 'The conversation and summary will appear in the note.' })
      onClose()
    } catch (e) {
      setBusy(false)
      setError((e as Error).message)
    }
  }

  return (
    <Sheet label="Transcribe a meeting" onClose={onClose} swipeToClose={!busy && !title.trim()}>
      <SheetHeader title="Transcribe a meeting" onClose={onClose} />
      <p className="mt-1 text-sm text-muted">
        Harbour records it, then writes a note with a summary and the whole conversation, with who said what. Everything is transcribed on
        your own server.
      </p>
      <label className="mt-4 block text-sm font-medium" htmlFor="meeting-title">
        Name
      </label>
      <input
        id="meeting-title"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        placeholder="Named from the conversation if left empty"
        className="field mt-1"
      />
      {canRecordCall ? (
        <label className="mt-4 flex cursor-pointer items-start gap-3 rounded-xl border border-line p-3">
          <input type="checkbox" checked={withCall} onChange={(e) => setWithCall(e.target.checked)} className="mt-1 accent-accent" />
          <span className="text-sm">
            <span className="flex items-center gap-1.5 font-medium">
              <MonitorSpeaker size={14} /> Also record the call’s sound
            </span>
            <span className="mt-0.5 block text-muted">
              {mac
                ? 'For a video call: records the sound of the other apps on this Mac, such as Zoom or Meet, and tells your voice apart from the others’. The first time, macOS asks to allow screen and system audio recording.'
                : 'For a video call. Choose the call’s tab or window, or the whole screen, and turn on “Share audio”. This also tells your voice apart from the others’.'}
            </span>
          </span>
        </label>
      ) : (
        <p className="mt-4 rounded-xl bg-accent-soft px-3 py-2 text-xs leading-relaxed text-ink">
          Only the microphone is recorded here. For a video call, use speakers rather than headphones so everyone is heard, or open Harbour
          in Chrome on a computer to record the call’s sound as well.
        </p>
      )}
      {error && <p className="mt-3 text-sm text-danger">{error}</p>}
      <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
        <button type="button" onClick={() => fileInput.current?.click()} disabled={busy} className="btn-text">
          <Upload size={14} /> Use a recording
        </button>
        <button type="button" onClick={start} disabled={busy} className="btn-primary">
          <Mic size={15} /> {busy ? 'Starting…' : 'Start recording'}
        </button>
      </div>
      <input
        ref={fileInput}
        type="file"
        accept="audio/*,video/*"
        hidden
        onChange={(e) => {
          const f = e.target.files?.[0]
          e.target.value = ''
          if (f) fromFile(f)
        }}
      />
    </Sheet>
  )
}
