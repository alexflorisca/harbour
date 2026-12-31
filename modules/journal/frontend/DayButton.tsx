import { CalendarDays } from 'lucide-react'
import { useRef, useState } from 'react'
import DatePicker from '@/components/DatePicker'
import { dayName } from './days'

/** The day an entry is about, tapped to choose another. */
export function DayButton({ day, today, onPick }: { day: string; today: string; onPick: (day: string) => void }) {
  const button = useRef<HTMLButtonElement>(null)
  const [open, setOpen] = useState(false)
  return (
    <>
      <button
        ref={button}
        type="button"
        onClick={() => setOpen(!open)}
        aria-label={`Day: ${dayName(day, today)}`}
        className="press -ml-2 flex h-8 min-w-0 items-center gap-1.5 rounded-full px-2 text-xs text-muted transition hover:bg-raised hover:text-ink"
      >
        <CalendarDays size={14} className="shrink-0" />
        <span className="truncate">{dayName(day, today)}</span>
      </button>
      {open && <DatePicker anchor={button.current} value={day} onPick={onPick} onClose={() => setOpen(false)} />}
    </>
  )
}
