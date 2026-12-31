/** Recording sound in the browser: voice memos, spoken commands and meetings. */

const MIME_CANDIDATES = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/webm', 'audio/ogg;codecs=opus']

/** A recorder in the best format this browser can write. */
export function newRecorder(stream: MediaStream): MediaRecorder {
  const mimeType = MIME_CANDIDATES.find((m) => MediaRecorder.isTypeSupported(m))
  const context = WEBKIT_LINUX ? new AudioContext() : null
  const recorder = new MediaRecorder(context ? through(context, stream) : stream, mimeType ? { mimeType } : undefined)
  if (context) recorder.addEventListener('stop', () => void context.close())
  recorder.addEventListener('start', () => running.add(recorder))
  recorder.addEventListener('stop', () => running.delete(recorder))
  return recorder
}

// The Linux app's web view, WebKitGTK. Its recorder writes nothing when it's given a microphone itself, but works with
// the same sound from the page's own mixer.
const WEBKIT_LINUX =
  typeof navigator !== 'undefined' && /Linux.*AppleWebKit\/605/.test(navigator.userAgent) && !/Chrome|Android/.test(navigator.userAgent)

function through(context: AudioContext, stream: MediaStream): MediaStream {
  const out = context.createMediaStreamDestination()
  context.createMediaStreamSource(stream).connect(out)
  return out.stream
}

const running = new Set<MediaRecorder>()
export const recordingNow = () => running.size > 0

export function audioFile(chunks: Blob[], name: string, mimeType: string | undefined): File {
  const type = mimeType || 'audio/webm'
  const ext = type.includes('mp4') ? 'm4a' : type.includes('ogg') ? 'ogg' : 'webm'
  return new File(chunks, `${name}.${ext}`, { type })
}

/** The loudest an analyser has just heard, from 0 to 1. `data` is reused between calls. */
export function peakOf(analyser: AnalyserNode, data: Uint8Array<ArrayBuffer>): number {
  analyser.getByteTimeDomainData(data)
  let peak = 0
  for (const v of data) peak = Math.max(peak, Math.abs(v - 128) / 128)
  return peak
}

/** What to tell someone when the microphone doesn't start. */
export function describeError(e: unknown): string {
  const name = e instanceof Error ? e.name : ''
  switch (name) {
    case 'NotAllowedError':
    case 'SecurityError':
      return 'Microphone access is blocked. Allow it for this site in your browser (the icon in the address bar). On a Mac, also check System Settings → Privacy & Security → Microphone and make sure your browser is switched on.'
    case 'NotFoundError':
    case 'OverconstrainedError':
      return 'No microphone was found. Plug one in or pick an input in System Settings → Sound.'
    case 'NotReadableError':
    case 'AbortError':
      return 'The microphone couldn’t start. Another app may be using it, or your browser lacks microphone permission in System Settings → Privacy & Security → Microphone.'
    default:
      return e instanceof Error ? e.message : String(e)
  }
}
