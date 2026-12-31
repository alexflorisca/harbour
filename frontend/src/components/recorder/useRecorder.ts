import { format } from 'date-fns'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { audioFile, describeError, newRecorder, peakOf } from '../../lib/recording'
import { takesText, useEscape, useKeydown } from '../../lib/useKeydown'

// Peak level (0-1) below which we treat the input as silent.
const SILENCE_THRESHOLD = 0.02
const SILENCE_WARN_AFTER_MS = 3000
// How often `onProgress` gets the recording so far: often enough that the server hears a pause soon after it starts.
const PROGRESS_MS = 250
const SLOW_PERMISSION_MS = 2500

type State = 'starting' | 'recording' | 'error'

/** Records from the microphone from when it is first shown until `stop`, or Escape (cancel), Enter or Space (keep).
 * `inline` is for a recorder that leaves the rest of the page in use: keys meant for a field or button are left alone. */
export function useRecorder({
  onClose,
  onSave,
  onProgress,
  inline = false,
}: {
  onClose: (kept: boolean) => void
  onSave: (file: File) => void
  onProgress?: (soFar: File) => void
  inline?: boolean
}) {
  const [state, setState] = useState<State>('starting')
  const [error, setError] = useState('')
  const [slowPermission, setSlowPermission] = useState(false)
  const [silent, setSilent] = useState(false)
  const [device, setDevice] = useState('')
  const [elapsed, setElapsed] = useState(0)
  const [levels, setLevels] = useState<number[]>(() => Array(40).fill(0.05))
  const recorder = useRef<MediaRecorder | null>(null)
  const chunks = useRef<Blob[]>([])
  const save = useRef(false)
  const onSaveRef = useRef(onSave)
  onSaveRef.current = onSave
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose
  const onProgressRef = useRef(onProgress)
  onProgressRef.current = onProgress

  useEffect(() => {
    let stream: MediaStream | null = null
    let raf = 0
    let timer = 0
    let ctx: AudioContext | null = null
    let cancelled = false
    const slowTimer = window.setTimeout(() => setSlowPermission(true), SLOW_PERMISSION_MS)

    const fail = (e: unknown) => {
      if (cancelled) return
      clearTimeout(slowTimer)
      setState('error')
      setError(describeError(e))
    }

    /** The recording ended by itself: what was recorded until then is kept. */
    const cutShort = (e: Error) => {
      if (cancelled) return
      if (!chunks.current.length) return fail(e)
      save.current = true
      if (recorder.current?.state === 'recording') recorder.current.stop()
      onCloseRef.current(true)
      toast(e.message, { description: 'What was recorded until then is kept.' })
      // Some browsers have stopped it already, and said so before this.
      window.setTimeout(keep, 1000)
    }
    let kept = false
    let keep = () => {}

    const start = async () => {
      // getUserMedia only exists on secure pages: https, localhost or 127.0.0.1.
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
        throw new Error(
          `Recording needs a secure page. Open the app at http://localhost:${window.location.port || 8000} or over HTTPS, not ${window.location.host}.`,
        )
      }
      const s = await navigator.mediaDevices.getUserMedia({ audio: true })
      if (cancelled) {
        s.getTracks().forEach((t) => t.stop())
        return
      }
      clearTimeout(slowTimer)
      stream = s
      const track = s.getAudioTracks()[0]
      setDevice(track?.label ?? '')
      track?.addEventListener('ended', () => cutShort(new Error('The microphone was disconnected.')))

      const rec = newRecorder(s)
      recorder.current = rec
      const recording = () => audioFile(chunks.current, `Voice memo ${format(new Date(), 'yyyy-MM-dd HH.mm')}`, rec.mimeType)
      rec.ondataavailable = (e) => {
        if (!e.data.size) return
        chunks.current.push(e.data)
        if (rec.state === 'recording') onProgressRef.current?.(recording())
      }
      rec.onerror = (e) => cutShort((e as ErrorEvent).error ?? new Error('The recording stopped.'))
      keep = () => {
        if (kept) return
        kept = true
        if (chunks.current.length) onSaveRef.current(recording())
        else fail(new Error('Nothing was recorded.'))
      }
      rec.onstop = () => save.current && keep()
      rec.start(onProgressRef.current ? PROGRESS_MS : 1000)
      setState('recording')
      const started = Date.now()
      timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 250)

      // The level meter is only feedback; recording works even if this part fails.
      try {
        ctx = new AudioContext()
        // Safari creates contexts suspended when they start outside a click.
        if (ctx.state === 'suspended') await ctx.resume().catch(() => undefined)
        const analyser = ctx.createAnalyser()
        analyser.fftSize = 256
        ctx.createMediaStreamSource(s).connect(analyser)
        const data = new Uint8Array(analyser.frequencyBinCount)
        let last = 0
        let lastSound = performance.now()
        let heardAny = false
        const tick = (t: number) => {
          if (t - last > 80) {
            const peak = peakOf(analyser, data)
            if (peak > SILENCE_THRESHOLD) {
              lastSound = t
              heardAny = true
            }
            // Only before any sound: quiet after speaking is someone thinking, or waiting for what they said to show.
            setSilent(ctx?.state === 'running' && !heardAny && t - lastSound > SILENCE_WARN_AFTER_MS)
            setLevels((l) => [...l.slice(1), Math.max(0.05, Math.min(1, peak * 2.2))])
            last = t
          }
          raf = requestAnimationFrame(tick)
        }
        raf = requestAnimationFrame(tick)
      } catch {
        /* no level meter */
      }
    }

    start().catch(fail)

    return () => {
      cancelled = true
      clearTimeout(slowTimer)
      cancelAnimationFrame(raf)
      clearInterval(timer)
      if (recorder.current?.state === 'recording') recorder.current.stop()
      stream?.getTracks().forEach((t) => t.stop())
      ctx?.close()
    }
  }, [])

  const stop = (keep: boolean) => {
    save.current = keep && state === 'recording'
    if (recorder.current?.state === 'recording') recorder.current.stop()
    onClose(save.current)
  }

  useEscape(() => (inline && takesText(document.activeElement) ? false : stop(false)))
  useKeydown((e) => {
    if (inline && takesText(e.target)) return
    if (inline && e.target instanceof Element && e.target.closest('button, a')) return
    if ((e.key === 'Enter' || e.code === 'Space') && state === 'recording') {
      e.preventDefault()
      stop(true)
    }
  })

  const mm = String(Math.floor(elapsed / 60)).padStart(2, '0')
  const ss = String(elapsed % 60).padStart(2, '0')
  return { state, error, slowPermission, silent, device, levels, time: `${mm}:${ss}`, stop }
}

export type Recording = ReturnType<typeof useRecorder>
