import { useQuery } from '@tanstack/react-query'
import { format, parseISO } from 'date-fns'
import { Mic, Users, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, type CalendarEvent } from '../../api'
import { canNotify } from '../../lib/notify'
import { dismiss, dismissed, mac, meetingKey, offerNow } from '../../lib/meetings'

/** A notification from the browser itself, for a page open in Chrome, Safari or Firefox. The Mac and Android apps
 * show their own. */
const canBrowserNotify = !mac && !canNotify && typeof Notification !== 'undefined'

function askToNotify() {
  if (canBrowserNotify && Notification.permission === 'default') void Notification.requestPermission().catch(() => undefined)
}

/** A floating card when one of today's meetings is about to start or has just started. */
export function MeetingOffer({ onRecord }: { onRecord: (event: CalendarEvent) => void }) {
  const today = useQuery({
    queryKey: ['meetings', 'today'],
    queryFn: () => api.meetingsToday(),
    refetchInterval: 5 * 60_000,
    refetchOnWindowFocus: true,
  })
  const [now, setNow] = useState(() => Date.now())
  const [, setHidden] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 20_000)
    return () => clearInterval(timer)
  }, [])
  const gone = dismissed()
  const meeting = (today.data?.meetings ?? []).find((m) => !m.recorded && !gone.includes(meetingKey(m)) && offerNow(m, now))
  const key = meeting ? meetingKey(meeting) : null
  const recordRef = useRef(onRecord)
  recordRef.current = onRecord
  useEffect(() => {
    if (!meeting || !key || !canBrowserNotify || Notification.permission !== 'granted') return
    const told = sessionStorage.getItem('meeting-notified')?.split('\n') ?? []
    if (told.includes(key)) return
    sessionStorage.setItem('meeting-notified', [...told, key].slice(-20).join('\n'))
    const n = new Notification(meeting.title, {
      body: `Starts at ${format(parseISO(meeting.start), 'HH:mm')}. Transcribe it?`,
      tag: key,
    })
    n.onclick = () => {
      window.focus()
      recordRef.current(meeting)
      n.close()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  if (!meeting) return null
  const start = parseISO(meeting.start)
  const started = start.getTime() <= now
  const later = () => {
    askToNotify()
    dismiss(meeting)
    setHidden((n) => n + 1)
  }
  return (
    <div
      role="status"
      className="animate-pop fixed right-4 bottom-[calc(5.5rem+env(safe-area-inset-bottom))] left-4 z-40 mx-auto max-w-sm rounded-2xl bg-panel p-4 shadow-float md:right-[calc(1.5rem+env(safe-area-inset-right))] md:bottom-[calc(1.5rem+env(safe-area-inset-bottom))] md:left-auto md:mx-0 md:w-80"
    >
      <div className="flex items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
          <Users size={17} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-xs text-muted">{started ? `Started at ${format(start, 'HH:mm')}` : `Starts at ${format(start, 'HH:mm')}`}</p>
          <p className="truncate font-medium">{meeting.title}</p>
          {!!meeting.attendees?.length && <p className="truncate text-xs text-muted">with {meeting.attendees.join(', ')}</p>}
        </div>
        <button onClick={later} aria-label="Not now" className="tap -mt-1 -mr-1 rounded-lg p-1.5 text-faint hover:bg-raised hover:text-ink">
          <X size={16} />
        </button>
      </div>
      <div className="mt-3 flex items-center justify-end gap-2">
        <button onClick={later} className="btn-text">
          Not now
        </button>
        <button
          onClick={() => {
            askToNotify()
            onRecord(meeting)
          }}
          className="btn-primary"
        >
          <Mic size={14} /> Transcribe
        </button>
      </div>
    </div>
  )
}
