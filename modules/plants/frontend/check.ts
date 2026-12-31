import { differenceInCalendarDays, format, parseISO } from 'date-fns'
import type { Plant } from './api'

/** "Check today", "Check tomorrow", "Check Thu", "Check 3 Jan". A check that has gone by is simply due, never late. */
export function checkLabel(next: string | null, today = new Date()): string | null {
  if (!next) return null
  const days = differenceInCalendarDays(parseISO(next), today)
  if (days <= 0) return 'Check today'
  if (days === 1) return 'Check tomorrow'
  if (days < 7) return `Check ${format(parseISO(next), 'EEE')}`
  return `Check ${format(parseISO(next), 'd MMM')}`
}

export const due = (p: Plant) => !!p.next_check && differenceInCalendarDays(parseISO(p.next_check), new Date()) <= 0
