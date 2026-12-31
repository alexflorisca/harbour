// @vitest-environment happy-dom
import { act, createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { beforeEach, expect, it, vi } from 'vitest'
import { useRecorder } from './useRecorder'

vi.mock('sonner', () => ({ toast: vi.fn() }))

let track: EventTarget & { label: string; stop: () => void }
let recorder: FakeRecorder

class FakeRecorder extends EventTarget {
  static isTypeSupported = () => true
  state = 'inactive'
  mimeType = 'audio/webm'
  ondataavailable?: (e: { data: Blob }) => void
  onstop?: () => void
  start() {
    recorder = this
    this.state = 'recording'
  }
  stop() {
    this.state = 'inactive'
    this.onstop?.()
  }
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('MediaRecorder', FakeRecorder)
  track = Object.assign(new EventTarget(), { label: 'Mic', stop: () => {} })
  vi.stubGlobal('navigator', {
    mediaDevices: { getUserMedia: async () => ({ getTracks: () => [track], getAudioTracks: () => [track] }) },
  })
})

async function record() {
  const onSave = vi.fn()
  const onClose = vi.fn()
  const Page = () => (useRecorder({ onSave, onClose }), null)
  await act(async () => createRoot(document.createElement('div')).render(createElement(Page)))
  return { onSave, onClose }
}

it.each(['recording', 'inactive'])('keeps what was recorded when the microphone goes (%s)', async (state) => {
  const { onSave, onClose } = await record()
  await act(async () => {
    recorder.ondataavailable?.({ data: new Blob(['words']) })
    recorder.state = state
    track.dispatchEvent(new Event('ended'))
    vi.advanceTimersByTime(2000)
  })
  expect(onClose).toHaveBeenCalledWith(true)
  expect(onSave).toHaveBeenCalledTimes(1)
})
