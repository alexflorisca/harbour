import { LocalNotifications } from '@capacitor/local-notifications'
import { Capacitor, registerPlugin, type PluginListenerHandle } from '@capacitor/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type Alert, type Task } from '../api'
import { useWaiting } from '../offline/outbox'
import { dismissKey, dismissed } from './meetings'
import { STILL } from './pageMotion'
import { tapsFrom } from './taps'

/** The app's own alerts, which also keep up with the server while it is closed. Older APKs don't have it. */
interface AlertsPlugin {
  /** Takes over what to alert about. Answers with the meetings put off from their notification. */
  set(options: {
    on: boolean
    morning: string
    leaveOut: string[]
    /** What the server said to alert about. */
    alerts: Alert[]
    /** Made on this phone and not yet sent, so the server doesn't know of them. */
    unsent: Alert[]
    /** Keys the server may still give, for things finished or put off on this phone. */
    skip: string[]
  }): Promise<{ dismissed: string[] }>
  /** Something was done from a notification. */
  addListener(event: 'changed', fn: () => void): Promise<PluginListenerHandle>
  addListener(event: string, fn: (e: { url: string }) => void): Promise<PluginListenerHandle>
  checkPermissions(): Promise<unknown>
}

const Alerts = registerPlugin<AlertsPlugin>('Alerts')
const alertsAlone = Capacitor.isPluginAvailable('Alerts')

/** Taps on a notification, with the address it leads to. */
export const alertTaps = tapsFrom(Alerts, 'open', () => canNotify && alertsAlone)

/** Only an app built with a plugin for it can notify; browsers skip all of this. */
export const canNotify = Capacitor.isNativePlatform() && Capacitor.isPluginAvailable('LocalNotifications')

const ON_KEY = 'notify-on'
const TIME_KEY = 'notify-time'
const EVENTS_KEY = 'notify-events'
const SIGNATURE_KEY = 'notify-signature'
const EVERY_MS = 15 * 60_000

export interface NotifySettings {
  on: boolean
  /** When the morning summary comes. */
  time: string
  /** Whether calendar events alert too, for someone whose other calendar app already does it. */
  events: boolean
}

export function getNotifySettings(): NotifySettings {
  return {
    on: localStorage.getItem(ON_KEY) !== 'off',
    time: localStorage.getItem(TIME_KEY) || '08:00',
    events: localStorage.getItem(EVENTS_KEY) !== 'off',
  }
}

export function setNotifySettings(s: NotifySettings) {
  localStorage.setItem(ON_KEY, s.on ? 'on' : 'off')
  localStorage.setItem(TIME_KEY, s.time)
  localStorage.setItem(EVENTS_KEY, s.events ? 'on' : 'off')
  localStorage.removeItem(SIGNATURE_KEY)
  window.dispatchEvent(new Event('notifychange'))
}

const leaveOut = (s: NotifySettings) => (s.events ? [] : ['event'])

/** A task's alert, as backend/app/alerts.py makes it. */
export function alertOf(t: Task): Alert | null {
  if (t.done || !t.due || !t.time || (t.waiting && t.due < t.waiting.until)) return null
  const at = `${t.due}T${t.time}`
  return {
    key: `task:${t.id}:${at}`,
    title: t.text,
    text: [t.time, t.list].filter(Boolean).join(' · '),
    at: `${at}:00`,
    url: `/tasks?task=${t.id}`,
    kind: 'task',
    starts: null,
    meeting: null,
    task: t.id,
    due: t.due,
  }
}

/** What changes made with no connection do to the server's alerts: ones to add, and keys of ones no longer wanted. */
export function changedHere(alerts: Alert[], open: Task[], done: Task[]): { unsent: Alert[]; skip: string[] } {
  const known = new Set(alerts.map((a) => a.key))
  const mine = open.map(alertOf).filter((a) => a !== null)
  const keys = new Map(mine.map((a) => [a.task, a.key]))
  const finished = new Set(done.map((t) => t.id))
  return {
    unsent: mine.filter((a) => !known.has(a.key)),
    skip: alerts
      .filter((a) => a.task && (finished.has(a.task) || (keys.has(a.task) && keys.get(a.task) !== a.key)))
      .map((a) => a.key),
  }
}

export function wording(a: Alert): string {
  const time = a.starts ? new Date(a.starts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : ''
  return a.text.replace('{time}', time)
}

function idOf(key: string): number {
  let h = 0
  for (const c of key) h = (Math.imul(h, 31) + c.charCodeAt(0)) | 0
  return 1 + (Math.abs(h) % 1_000_000_000)
}

const MEETING_ACTIONS = 'MEETING'

async function allowed(): Promise<boolean> {
  let { display } = await LocalNotifications.checkPermissions()
  if (display === 'prompt' || display === 'prompt-with-rationale') display = (await LocalNotifications.requestPermissions()).display
  return display === 'granted'
}

async function clearScheduled() {
  const { notifications } = await LocalNotifications.getPending()
  if (notifications.length) await LocalNotifications.cancel({ notifications: notifications.map((p) => ({ id: p.id })) })
}

/** For an APK without the Alerts plugin: what is known now, which only changes while the app is open. */
async function schedule(alerts: Alert[]) {
  const signature = JSON.stringify(alerts.map((a) => [a.key, a.at, a.text]))
  if (localStorage.getItem(SIGNATURE_KEY) === signature || !(await allowed())) return
  await clearScheduled()
  const coming = alerts.filter((a) => Date.parse(a.at) > Date.now())
  if (coming.length) {
    await LocalNotifications.schedule({
      notifications: coming.map((a) => ({
        id: idOf(a.key),
        title: a.title,
        body: wording(a),
        largeBody: wording(a),
        schedule: { at: new Date(a.at), allowWhileIdle: true },
        extra: { url: a.url, meeting: a.meeting },
        ...(a.meeting ? { actionTypeId: MEETING_ACTIONS } : {}),
      })),
    })
  }
  localStorage.setItem(SIGNATURE_KEY, signature)
}

/** What a change to moves the alerts with it. */
const BEHIND_ALERTS = ['tasks', 'reminders', 'calendar', 'meetings']

/** Keeps the phone's alerts in step with the server and with changes made here, and opens the right page on a tap. */
export function useNotifications() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const waiting = useWaiting() > 0
  const alerts = useQuery({
    queryKey: ['alerts'],
    queryFn: () => {
      const s = getNotifySettings()
      return api.alerts(s.time, leaveOut(s))
    },
    enabled: canNotify,
    refetchInterval: EVERY_MS,
  })
  const tasks = useQuery({ queryKey: ['tasks', 'open', null], queryFn: () => api.tasks(false), enabled: canNotify })

  useEffect(() => {
    if (!canNotify) return
    const again = () => void qc.invalidateQueries({ queryKey: ['alerts'] })
    let soon: ReturnType<typeof setTimeout> | undefined
    const stop = qc.getQueryCache().subscribe((e) => {
      if (e.type !== 'updated' || e.action.type !== 'invalidate' || !BEHIND_ALERTS.includes(e.query.queryKey[0] as string)) return
      clearTimeout(soon)
      soon = setTimeout(again, 500)
    })
    window.addEventListener('notifychange', again)
    return () => {
      stop()
      clearTimeout(soon)
      window.removeEventListener('notifychange', again)
    }
  }, [qc])

  useEffect(() => {
    if (!canNotify) return
    const listeners: Promise<PluginListenerHandle>[] = []
    const stopTaps = alertTaps.on((e) => navigate(e.url, { state: STILL }))
    if (alertsAlone) {
      listeners.push(
        Alerts.addListener('changed', () => {
          for (const key of ['tasks', 'brief', 'stats', 'calendar']) void qc.invalidateQueries({ queryKey: [key] })
        }),
      )
    } else {
      LocalNotifications.registerActionTypes({
        types: [
          {
            id: MEETING_ACTIONS,
            actions: [
              { id: 'transcribe', title: 'Transcribe', foreground: true },
              { id: 'later', title: 'Not now', foreground: false },
            ],
          },
        ],
      }).catch(() => {})
    }
    // Also with the plugin, for one shown by the app before it was updated.
    listeners.push(
      LocalNotifications.addListener('localNotificationActionPerformed', (a) => {
        const meeting = a.notification.extra?.meeting
        if (a.actionId === 'later' && typeof meeting === 'string') return dismissKey(meeting)
        const url = a.notification.extra?.url
        if (typeof url === 'string') navigate(url)
      }),
    )
    return () => {
      stopTaps()
      for (const l of listeners) void l.then((h) => h.remove())
    }
  }, [navigate, qc])

  useEffect(() => {
    if (!canNotify || !alerts.data) return
    const run = async () => {
      const s = getNotifySettings()
      const all = alerts.data.alerts
      const { unsent, skip } = waiting
        ? changedHere(all, tasks.data ?? [], qc.getQueryData<Task[]>(['tasks', 'done', null]) ?? [])
        : { unsent: [], skip: [] }
      const gone = dismissed()
      skip.push(...all.filter((a) => a.meeting && gone.includes(a.meeting)).map((a) => a.key))
      if (alertsAlone) {
        if (s.on) await allowed()
        const put = await Alerts.set({ on: s.on, morning: s.time, leaveOut: leaveOut(s), alerts: all, unsent, skip })
        put.dismissed.forEach(dismissKey)
        // Left over from before the app could do this itself, they would come twice.
        await clearScheduled()
      } else {
        await schedule(s.on ? [...all.filter((a) => !skip.includes(a.key)), ...unsent] : [])
      }
    }
    void run().catch(() => {})
    window.addEventListener('notifychange', run)
    return () => window.removeEventListener('notifychange', run)
  }, [alerts.data, tasks.data, waiting, qc])
}
