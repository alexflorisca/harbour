import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { type CalendarEvent } from '../api'
import { canNotify } from '../lib/notify'
import { mac, onStartMeeting } from '../lib/meetings'
import { MeetingOffer } from './meetings/MeetingOffer'
import { MeetingSetup } from './meetings/MeetingSetup'
import { RecordingBar } from './meetings/RecordingBar'
import { type Session } from './meetings/recording'
import { useSystemNotifications } from './meetings/useSystemNotifications'

/** Meetings: the offer to record one that's starting, the sheet that starts a recording, and the bar that shows
 * while it records. The note opens as the recording starts, so notes can be written alongside it. */
export default function Meetings({ offer }: { offer: boolean }) {
  const [setup, setSetup] = useState<{ event: CalendarEvent | null } | null>(null)
  const [session, setSession] = useState<Session | null>(null)
  const open = (event: CalendarEvent | null) => {
    if (session) toast('A meeting is already being recorded', { description: 'Stop it first to start another.' })
    else setSetup({ event })
  }
  const openRef = useRef(open)
  openRef.current = open
  useEffect(() => onStartMeeting((event) => openRef.current(event)), [])
  useSystemNotifications(offer, (m) => openRef.current(m))
  return (
    <>
      {/* The Mac and Android apps tell of a meeting with a notification of their own instead. */}
      {offer && !mac && !canNotify && !session && !setup && <MeetingOffer onRecord={(event) => setSetup({ event })} />}
      {setup && (
        <MeetingSetup
          event={setup.event}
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
