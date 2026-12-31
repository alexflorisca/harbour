import { Mic } from 'lucide-react'
import { usePhoneRecordings, usePhoneRecordingsSwitch, type RecordingsStatus } from '../../lib/phoneRecordings'
import { Card, Switch } from './parts'

const count = (n: number) => `${n} ${n === 1 ? 'recording' : 'recordings'}`

/** How it is going, in a line. */
function progress(s: RecordingsStatus): string {
  if (!s.allowed) return 'Stopped: Harbour isn’t allowed to read this phone’s audio.'
  if (s.problem && s.waiting) return `${count(s.waiting)} waiting. ${s.problem}`
  if (s.waiting) return `Sending ${count(s.waiting)}…`
  if (s.sent) return `${count(s.sent)} sent so far.`
  return 'Your next recording becomes a note soon after you finish it.'
}

/** Recordings made in the phone's own recorder app, made into notes. Only there in the Android app. */
export function PhoneRecordings() {
  const status = usePhoneRecordings()
  const { on, off, older } = usePhoneRecordingsSwitch()
  if (!status?.supported) return null
  const working = status.on && status.allowed
  return (
    <Card
      icon={<Mic size={18} />}
      title="Phone recordings"
      description="What you record in your phone’s recorder app becomes a note, written out on your server with the recording attached. Phone calls are left out, and nothing on your phone changes."
    >
      <div className="flex items-center gap-3 text-sm">
        <div className="min-w-0 flex-1">
          <p className="font-medium">Make notes from new recordings</p>
          {status.on && <p className="text-muted">{progress(status)}</p>}
        </div>
        <Switch
          label="Make notes from new recordings"
          on={working}
          disabled={on.isPending || off.isPending}
          onChange={(next) => (next ? on.mutate() : off.mutate())}
        />
      </div>
      {working && status.older > 0 && (
        <div className="flex items-center gap-3 text-sm">
          <p className="min-w-0 flex-1 text-muted">{count(status.older)} from before you turned this on.</p>
          <button type="button" onClick={() => older.mutate()} disabled={older.isPending} className="btn-outline btn-small shrink-0">
            Add {status.older === 1 ? 'it' : 'them'} too
          </button>
        </div>
      )}
      {working && (
        <p className="text-xs text-faint">
          In Google’s Recorder, keep “Access recordings in other apps” turned on in its settings, or Harbour can’t see them.
        </p>
      )}
    </Card>
  )
}
