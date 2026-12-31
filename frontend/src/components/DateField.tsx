import clsx from 'clsx'
import { format, parseISO } from 'date-fns'
import { useRef, useState } from 'react'
import DatePicker from './DatePicker'

/** A form's date: a button that says it, opening the app's own `DatePicker`. */
export default function DateField({
  label,
  value,
  onPick,
  empty = 'Pick a day',
  clearLabel,
  className,
}: {
  /** What the date is, for screen readers. */
  label: string
  /** ISO date, or '' for none yet. */
  value: string
  onPick: (iso: string) => void
  empty?: string
  clearLabel?: string
  className?: string
}) {
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  return (
    <>
      <button
        ref={button}
        type="button"
        aria-label={`${label} ${value ? format(parseISO(value), 'EEE d MMM yyyy') : empty}`}
        onClick={() => setOpen(!open)}
        className={clsx('press text-left', !value && 'text-faint', className)}
      >
        {value ? format(parseISO(value), 'EEE d MMM') : empty}
      </button>
      {open && <DatePicker anchor={button.current} value={value} clearLabel={clearLabel} onPick={onPick} onClose={() => setOpen(false)} />}
    </>
  )
}
