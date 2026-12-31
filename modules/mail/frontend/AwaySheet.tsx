import SheetHeader from '@/components/SheetHeader'
import Sheet from '@/components/Sheet'
import { useComeBack } from './comeBack'
import type { Inbox } from './api'
import { waitingNudges } from './days'
import { whenWords } from './when'

/** Everything put off until a day: mail kept for later, and emails sent with a reminder. Soonest first. */
export function AwaySheet({ v, onOpen, onClose }: { v: Inbox; onOpen: (id: string) => void; onClose: () => void }) {
  const { keep, putAway } = useComeBack()
  const rows = [
    ...(v.away ?? []).map((t) => ({
      key: `later ${t.id}`,
      id: t.id,
      who: t.sender,
      subject: t.subject,
      at: t.until!,
      when: `Comes back ${whenWords(t.until!)}`,
      stop: 'Bring back',
      onStop: () => void keep(t.id, { later: false }, t),
    })),
    ...waitingNudges(v).map((n) => ({
      key: `nudge ${n.id}`,
      id: n.id,
      who: `To ${n.to}`,
      subject: n.subject,
      at: n.at,
      when: `Comes back ${whenWords(n.at)} if nobody replies`,
      stop: 'Don’t remind',
      onStop: () => void putAway(n.id),
    })),
  ].sort((a, b) => a.at.localeCompare(b.at))
  return (
    <Sheet label="Coming back" onClose={onClose} size="lg">
      <SheetHeader title="Coming back" onClose={onClose} />
      <div className="-mx-5 mt-3 min-h-0 flex-1 overflow-y-auto px-5">
        {!rows.length && <p className="py-4 text-sm text-muted">Nothing is waiting to come back.</p>}
        <ul className="divide-y divide-line/60">
          {rows.map((r) => (
            <li key={r.key} className="flex items-center gap-2 py-2.5">
              <button onClick={() => onOpen(r.id)} className="min-w-0 flex-1 text-left">
                <span className="block truncate text-sm font-medium">{r.who}</span>
                <span className="block truncate text-sm text-muted">{r.subject}</span>
                <span className="block text-xs text-faint">{r.when}</span>
              </button>
              <button onClick={r.onStop} className="pill">
                {r.stop}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </Sheet>
  )
}
