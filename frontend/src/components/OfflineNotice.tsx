import { CloudOff } from 'lucide-react'
import { plural } from '../lib/format'
import { useLostTouch } from '../lib/reach'
import { useWaiting } from '../offline/outbox'

/**
 * Says so when the device has been offline for a while, or online but not reaching Harbour (the server restarting, the
 * tailnet off). Pages show what is kept on the device meanwhile, which may be out of date. Changes made meanwhile are
 * kept on the device and sent later. On a phone it stands where toasts do, beside the add button (index.css).
 */
export default function OfflineNotice() {
  const reach = useLostTouch()
  const waiting = useWaiting()

  if (reach === 'ok') return null
  return (
    <div role="status" data-offline-notice className="pointer-events-none fixed z-40 flex animate-fade">
      <span className="flex items-center gap-2 bg-panel text-[0.8125rem] leading-[1.3] font-medium text-ink shadow-lift">
        <CloudOff size={16} className="shrink-0 text-accent" />
        <span>
          {reach === 'unreachable' ? 'Can’t reach Harbour' : 'Offline'}
          {waiting > 0 && ` · ${plural(waiting, 'change')} to send`}
        </span>
      </span>
    </div>
  )
}
