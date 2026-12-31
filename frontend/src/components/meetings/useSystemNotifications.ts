import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api, type Meeting } from '../../api'
import { dismissKey, dismissed, mac, meetingKey } from '../../lib/meetings'

/** The meetings in the next couple of days, kept for notifications outside the page: the Mac app schedules Mac
 * notifications for them, and a tap on one (or on Android's) opens the recorder for that meeting. */
export function useSystemNotifications(on: boolean, open: (m: Meeting, now: boolean) => void) {
  const location = useLocation()
  const navigate = useNavigate()
  const upcoming = useQuery({
    queryKey: ['meetings', 'upcoming'],
    queryFn: () => api.meetingsToday(2),
    enabled: on,
    refetchInterval: 15 * 60_000,
  })
  const meetings = upcoming.data?.meetings
  const find = (key: string) => meetings?.find((m) => meetingKey(m) === key)

  useEffect(() => {
    if (!mac || !meetings) return
    mac.postMessage({
      type: 'meetings',
      meetings: meetings
        .filter((m) => !m.recorded && !dismissed().includes(meetingKey(m)))
        .map((m) => ({ key: meetingKey(m), title: m.title, start: m.start, attendees: m.attendees ?? [] })),
    })
  }, [meetings])

  const findRef = useRef(find)
  findRef.current = find
  const openRef = useRef(open)
  openRef.current = open
  useEffect(() => {
    const found = (now: boolean) => (e: Event) => {
      const m = findRef.current((e as CustomEvent<string>).detail)
      if (m) openRef.current(m, now)
    }
    const opened = found(false)
    // Its Transcribe button, rather than the notification itself.
    const transcribe = found(true)
    const later = (e: Event) => dismissKey((e as CustomEvent<string>).detail)
    window.addEventListener('harbour:open-meeting', opened)
    window.addEventListener('harbour:transcribe-meeting', transcribe)
    window.addEventListener('harbour:dismiss-meeting', later)
    return () => {
      window.removeEventListener('harbour:open-meeting', opened)
      window.removeEventListener('harbour:transcribe-meeting', transcribe)
      window.removeEventListener('harbour:dismiss-meeting', later)
    }
  }, [])

  // A tapped Android notification opens ?meeting=<key>.
  const wanted = new URLSearchParams(location.search).get('meeting')
  useEffect(() => {
    if (!wanted || !meetings) return
    const m = meetings.find((x) => meetingKey(x) === wanted)
    const rest = new URLSearchParams(location.search)
    rest.delete('meeting')
    navigate({ pathname: location.pathname, search: rest.toString() }, { replace: true })
    if (m) openRef.current(m, false)
    else toast('That meeting is over', { description: 'You can still transcribe a recording of it from the add menu.' })
  }, [wanted, meetings, location.pathname, location.search, navigate])
}
