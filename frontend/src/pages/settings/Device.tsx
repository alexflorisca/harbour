import clsx from 'clsx'
import { Bell, Server } from 'lucide-react'
import { useEffect, useState } from 'react'
import { getNotifySettings, setNotifySettings } from '../../lib/notify'
import { changeServerAddress, getServerAddress } from '../../lib/serverAddress'
import { Card } from './parts'

export function Notifications() {
  const [s, setS] = useState(getNotifySettings)
  const change = (next: typeof s) => {
    setS(next)
    setNotifySettings(next)
  }
  return (
    <Card
      icon={<Bell size={18} />}
      title="Notifications"
      description="Tasks at the time you gave them, a morning summary of what is due that day, and bookings an hour before."
    >
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-2">
          <input type="checkbox" className="size-4" checked={s.on} onChange={(e) => change({ ...s, on: e.target.checked })} />
          Notify me
        </label>
        <label className={clsx('flex items-center gap-2', !s.on && 'text-faint')}>
          Summary at
          <input
            type="time"
            value={s.time}
            disabled={!s.on}
            onChange={(e) => e.target.value && change({ ...s, time: e.target.value })}
            className="rounded-lg border border-line bg-bg px-2 py-1"
          />
        </label>
        <label className={clsx('flex items-center gap-2', !s.on && 'text-faint')}>
          <input
            type="checkbox"
            className="size-4"
            checked={s.events}
            disabled={!s.on}
            onChange={(e) => change({ ...s, events: e.target.checked })}
          />
          Calendar events, when Google Calendar would
        </label>
      </div>
    </Card>
  )
}

export function ServerAddress() {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    getServerAddress().then(setUrl, () => {})
  }, [])
  return (
    <Card
      icon={<Server size={18} />}
      title="Server"
      description="The Harbour server this app opens. Change it if your server moves to a new address."
    >
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <code className="min-w-0 flex-1 truncate rounded-lg bg-bg px-2 py-1">{url ?? '…'}</code>
        <button type="button" onClick={() => changeServerAddress()} className="btn-outline btn-small">
          Change
        </button>
      </div>
    </Card>
  )
}
