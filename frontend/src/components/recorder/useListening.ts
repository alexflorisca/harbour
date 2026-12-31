import { useRef, useState } from 'react'
import { api, ApiError, type VoiceAction } from '../../api'
import { newId } from '../../lib/newId'

/** Sends a recording to the server as it is made, for the words to show while someone is still speaking. Pass
 * `progress` to a recorder, and the whole recording to `finish` once it stops. Unless `planning` is off, the tasks
 * and notes in what was said come back too. */
export function useListening({ planning = true } = {}) {
  const [session] = useState(newId)
  const [live, setLive] = useState<{ text: string; actions: VoiceAction[]; planning?: boolean }>({ text: '', actions: [] })
  const sending = useRef<Promise<void> | null>(null)
  const stopped = useRef(false)
  // The recording so far, waiting to go when the send before it is answered.
  const waiting = useRef<File | null>(null)
  // How much of the recording the server has: each send is only what came after.
  const received = useRef(0)

  const listen = async (soFar: Blob, final = false) => {
    try {
      const res = await api.voiceListen(session, soFar.slice(received.current), { final, planning, start: received.current })
      received.current = res.received
      return res
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 409)) throw e
      // The server lost the start of the recording, as after a restart: send it all.
      const res = await api.voiceListen(session, soFar, { final, planning, start: 0 })
      received.current = res.received
      return res
    }
  }

  // The server answers at once with what it has worked out so far, so sending as the audio comes in keeps the
  // page up to date. One send at a time; audio that comes in meanwhile goes with the next.
  const progress = (soFar: File) => {
    if (stopped.current) return
    if (sending.current) {
      waiting.current = soFar
      return
    }
    sending.current = listen(soFar)
      .then((res) => {
        if (!stopped.current) setLive(res)
      })
      // A missed send costs nothing: the next one carries on from what the server has.
      .catch(() => undefined)
      .finally(() => {
        sending.current = null
        const next = waiting.current
        waiting.current = null
        if (next) progress(next)
      })
  }

  const finish = async (file: File) => {
    stopped.current = true
    await sending.current
    return listen(file, true)
  }

  return { live, progress, finish }
}
