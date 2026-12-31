import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { canNotify } from '../lib/notify'
import { mac, onStartMeeting, type StartMeeting } from '../lib/meetings'
import { MeetingOffer } from './meetings/MeetingOffer'
import { MeetingSetup } from './meetings/MeetingSetup'
import { RecordingBar } from './meetings/RecordingBar'
import { type Session } from './meetings/recording'
import { useSystemNotifications } from './meetings/useSystemNotifications'

/** Meetings: the offer to record one that's starting, the sheet that starts a recording, and the bar that shows
 * while it records. The note opens as the recording starts, so notes can be written alongside it. */
export default function Meetings({ offer }: { offer: boolean }) {
  const [setup, setSetup] = useState<StartMeeting | null>(null)
  const [session, setSession] = useState<Session | null>(null)
  const open = (start: StartMeeting) => {
    if (session) toast('A meeting is already being recorded', { description: 'Stop it first to start another.' })
    else if (!setup) setSetup(start)
  }
  const openRef = useRef(open)
  openRef.current = open
  useEffect(() => onStartMeeting((start) => openRef.current(start)), [])
  useSystemNotifications(offer, (start) => openRef.current(start))
  return (
    <>
      {/* The Mac and Android apps tell of a meeting with a notification of their own instead. */}
      {offer && !mac && !canNotify && !session && !setup && <MeetingOffer onRecord={(event, now) => setSetup({ event, now })} />}
      {setup && (
        <MeetingSetup
          event={setup.event}
          now={setup.now}
          byItself={setup.byItself}
          onClose={() => setSetup(null)}
          onStarted={(s) => {
            setSetup(null)
            setSession(s)
          }}
        />
      )}
      {session && <RecordingBar session={session} onDone={() => setSession(null)} />}
    </>
  )
}
