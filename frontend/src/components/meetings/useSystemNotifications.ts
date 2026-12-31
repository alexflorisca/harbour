import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api } from '../../api'
import { dismissKey, dismissed, due, mac, meetingKey, type StartMeeting } from '../../lib/meetings'
import { showError } from '../../lib/showError'

/** The meetings of the next week, kept for what happens outside the page: the Mac app schedules Mac notifications for
 * them and has the planned ones recorded when they start, and a tap on one (or on Android's) opens the recorder for that meeting. */
export function useSystemNotifications(on: boolean, open: (start: StartMeeting) => void) {
  const location = useLocation()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const upcoming = useQuery({
    queryKey: ['meetings', 'upcoming'],
    queryFn: () => api.meetingsToday(7),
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
        .filter((m) => !m.recorded && (m.planned || !dismissed().includes(meetingKey(m))))
        .map((m) => ({ key: meetingKey(m), title: m.title, start: m.start, end: m.end, attendees: m.attendees ?? [], planned: !!m.planned })),
    })
  }, [meetings])

  const knownRef = useRef(meetings)
  knownRef.current = meetings
  const findRef = useRef(find)
  findRef.current = find
  const openRef = useRef(open)
  openRef.current = open
  useEffect(() => {
    const found = (now: boolean) => (e: Event) => {
      const m = findRef.current((e as CustomEvent<string>).detail)
      if (m) openRef.current({ event: m, now })
    }
    const opened = found(false)
    // Its Transcribe button, rather than the notification itself.
    const transcribe = found(true)
    // The Mac app says when to look again: its window is often closed, and web views stop a hidden page's timers.
    const check = () => void qc.refetchQueries({ queryKey: ['meetings', 'upcoming'] })
    const begin = async () => {
      // As it is now, or as it was last known if the server can't say.
      const fresh = await api.meetingsToday(7).catch(() => null)
      const m = (fresh?.meetings ?? knownRef.current)?.find((x) => due(x))
      if (m) openRef.current({ event: m, now: true, byItself: true })
      void qc.invalidateQueries({ queryKey: ['meetings'] })
    }
    const unplan = async (e: Event) => {
      const m = findRef.current((e as CustomEvent<string>).detail)
      if (m) await api.planMeeting(m.id, false).catch(showError)
      void qc.invalidateQueries({ queryKey: ['meetings'] })
    }
    const later = (e: Event) => dismissKey((e as CustomEvent<string>).detail)
    window.addEventListener('harbour:open-meeting', opened)
    window.addEventListener('harbour:transcribe-meeting', transcribe)
    window.addEventListener('harbour:dismiss-meeting', later)
    window.addEventListener('harbour:check-meetings', check)
    window.addEventListener('harbour:begin-meeting', begin)
    window.addEventListener('harbour:unplan-meeting', unplan)
    return () => {
      window.removeEventListener('harbour:open-meeting', opened)
      window.removeEventListener('harbour:transcribe-meeting', transcribe)
      window.removeEventListener('harbour:dismiss-meeting', later)
      window.removeEventListener('harbour:check-meetings', check)
      window.removeEventListener('harbour:begin-meeting', begin)
      window.removeEventListener('harbour:unplan-meeting', unplan)
    }
  }, [qc])

  // A tapped Android notification opens ?meeting=<key>.
  const wanted = new URLSearchParams(location.search).get('meeting')
  useEffect(() => {
    if (!wanted || !meetings) return
    const m = meetings.find((x) => meetingKey(x) === wanted)
    const rest = new URLSearchParams(location.search)
    rest.delete('meeting')
    navigate({ pathname: location.pathname, search: rest.toString() }, { replace: true })
    if (m) openRef.current({ event: m, now: false })
    else toast('That meeting is over', { description: 'You can still transcribe a recording of it from the add menu.' })
  }, [wanted, meetings, location.pathname, location.search, navigate])
}
