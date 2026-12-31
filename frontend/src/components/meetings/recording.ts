import { toast } from 'sonner'
import type { Item } from '../../api'
import { mac, macCall } from '../../lib/meetings'
import { peakOf } from '../../lib/recording'

export interface Session {
  note: Item
  streams: MediaStream[]
  /** What is recorded: the microphone, or the microphone on the left and the call on the right. */
  recorded: MediaStream
  context: AudioContext | null
  withCall: boolean
  /** The Mac app is recording the call's sound itself, to send when the meeting stops. */
  macCall: boolean
}

/** Warns before the page is left, which would lose a recording that has no other copy yet. Returns what stops it. */
export function warnBeforeLeaving(): () => void {
  const warn = (e: BeforeUnloadEvent) => e.preventDefault()
  window.addEventListener('beforeunload', warn)
  return () => window.removeEventListener('beforeunload', warn)
}

export function download(file: File) {
  const url = URL.createObjectURL(file)
  const a = document.createElement('a')
  a.href = url
  a.download = file.name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}

/** Has the browser share a call's sound, from the tab, window or screen the person picks. Null when they shared one
 *  without its sound. What's opened goes in `streams`, for the caller to stop. */
export async function shareCall(streams: MediaStream[]): Promise<MediaStream | null> {
  const call = await navigator.mediaDevices.getDisplayMedia({
    video: true,
    audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
    systemAudio: 'include',
    // Which window or tab is shared doesn't matter; only its sound is kept.
    selfBrowserSurface: 'exclude',
  } as DisplayMediaStreamOptions)
  streams.push(call)
  if (call.getAudioTracks().length) return call
  toast('No call sound was shared', {
    description: 'Recording your microphone only. Next time, turn on “Share audio” when choosing what to share.',
  })
  call.getTracks().forEach((t) => t.stop())
  return null
}

/** The microphone on the left and the call on the right, so the server can tell who's in the room. */
export async function micAndCall(mic: MediaStream, call: MediaStream) {
  const context = new AudioContext()
  if (context.state === 'suspended') await context.resume().catch(() => undefined)
  const merger = context.createChannelMerger(2)
  context.createMediaStreamSource(mic).connect(merger, 0, 0)
  context.createMediaStreamSource(new MediaStream(call.getAudioTracks())).connect(merger, 0, 1)
  const out = context.createMediaStreamDestination()
  out.channelCount = 2
  merger.connect(out)
  return { context, recorded: out.stream }
}

/** Has the Mac app record the call's sound itself; false, with a word on why, when it can't. */
export async function macRecordsCall(item: string): Promise<boolean> {
  mac?.postMessage({ type: 'callStart', item })
  try {
    // The first time, macOS asks whether Harbour may record the screen and system audio.
    await macCall(item, (s) => s === 'started', 60_000)
    return true
  } catch (e) {
    toast('Recording your microphone only', { description: (e as Error).message, duration: 15_000 })
    return false
  }
}

/** Calls `hear` about eight times a second with how loud a stream is, from 0 to 1. Returns what stops it. */
export function watchLevel(stream: MediaStream, hear: (level: number) => void): () => void {
  let raf = 0
  let ctx: AudioContext | null = null
  try {
    ctx = new AudioContext()
    const analyser = ctx.createAnalyser()
    analyser.fftSize = 256
    ctx.createMediaStreamSource(stream).connect(analyser)
    const data = new Uint8Array(analyser.frequencyBinCount)
    let last = 0
    const tick = (t: number) => {
      if (t - last > 120) {
        hear(Math.min(1, peakOf(analyser, data) * 2.5))
        last = t
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
  } catch {
    // The level is only feedback.
  }
  return () => {
    cancelAnimationFrame(raf)
    ctx?.close().catch(() => undefined)
  }
}
