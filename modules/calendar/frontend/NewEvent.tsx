import { differenceInCalendarDays, parseISO } from 'date-fns'
import { useMemo } from 'react'
import type { NewEventProps } from '@/module'
import EventForm, { type Draft } from './EventForm'

/** The calendar's form over any page, filled in with what's known of the event it was opened from. */
export default function NewEvent({ draft, reading, source, onClose, onAdded }: NewEventProps) {
  const start = useMemo<Draft>(
    () => ({
      day: draft.day,
      at: draft.at,
      title: draft.title,
      minutes: draft.minutes ?? 60,
      days: draft.last && !draft.at ? Math.max(1, differenceInCalendarDays(parseISO(draft.last), parseISO(draft.day)) + 1) : 1,
      location: draft.location ?? '',
    }),
    [draft],
  )
  return <EventForm draft={start} reading={reading} source={source} onClose={onClose} onSaved={() => onAdded?.()} />
}
