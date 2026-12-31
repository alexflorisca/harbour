import type { ReactNode } from 'react'
import Card from './recorder/Card'
import FullScreen from './recorder/FullScreen'
import { useRecorder } from './recorder/useRecorder'

/** Records from the microphone. `onClose` says whether the recording was kept, in which case `onSave` follows.
 * `onProgress` gets the whole recording so far a few times a second.
 * `children` show under the level meter. `immersive` fills the screen with just the recording, for a voice memo. */
export default function Recorder({
  onClose,
  onSave,
  onProgress,
  saveLabel = 'Stop & save',
  hint = 'It will be transcribed automatically.',
  children,
  immersive,
}: {
  onClose: (kept: boolean) => void
  onSave: (file: File) => void
  onProgress?: (soFar: File) => void
  saveLabel?: string
  hint?: string
  children?: ReactNode
  immersive?: boolean
}) {
  const recording = useRecorder({ onClose, onSave, onProgress })
  if (immersive && recording.state !== 'error') return <FullScreen recording={recording} saveLabel={saveLabel} hint={hint} />
  return (
    <Card recording={recording} saveLabel={saveLabel} hint={hint}>
      {children}
    </Card>
  )
}
