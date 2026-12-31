import { CalendarDays, Clock } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import DatePicker from '@/components/DatePicker'
import PopMenu, { PopMenuItem } from '@/components/PopMenu'
import { onDay, shortWhen, type When } from './when'

/** When to bring an email back: a few likely moments, a day from the calendar, and whatever else applies (`more`).
 * Opens by `anchor`, over whatever it's in. */
export function WhenMenu({
  label,
  anchor,
  choices,
  more = [],
  onPick,
  onClose,
}: {
  label: string
  anchor: HTMLElement
  choices: When[]
  more?: { icon: ReactNode; label: string; onClick: () => void }[]
  onPick: (at: string) => void
  onClose: () => void
}) {
  const [picking, setPicking] = useState(false)
  if (picking)
    return (
      <DatePicker
        anchor={anchor}
        value=""
        onClose={onClose}
        onPick={(iso) => {
          const d = onDay(iso)
          if (d) onPick(d.toISOString())
          else toast.error('That day has gone. Pick a later one.')
        }}
      />
    )
  const then = (run: () => void) => () => {
    onClose()
    run()
  }
  return (
    <PopMenu label={label} heading anchor={anchor} width="w-64" onClose={onClose}>
      {choices.map((c) => (
        <PopMenuItem
          key={c.label}
          icon={<Clock size={15} />}
          end={<span className="shrink-0 text-xs text-faint tabular-nums">{shortWhen(c.at)}</span>}
          onClick={then(() => onPick(c.at.toISOString()))}
        >
          {c.label}
        </PopMenuItem>
      ))}
      <PopMenuItem icon={<CalendarDays size={15} />} onClick={() => setPicking(true)}>
        Pick a day
      </PopMenuItem>
      {more.map((m) => (
        <PopMenuItem key={m.label} icon={m.icon} onClick={then(m.onClick)}>
          {m.label}
        </PopMenuItem>
      ))}
    </PopMenu>
  )
}
