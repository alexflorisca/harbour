import {
  CalendarDays,
  Contact,
  Flower2,
  Leaf,
  ListChecks,
  Luggage,
  PiggyBank,
  Receipt,
  Repeat,
  UtensilsCrossed,
  BellRing,
  type LucideIcon,
} from 'lucide-react'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { isToday } from 'date-fns'
import { api, type Contact as Person, type FoundRecord } from '../api'
import { smartDate } from './format'
import { openInside } from './openLink'
import { contactPage, keptPeople, nameOf } from './people'
import { useReach } from './reach'

/** Things kept outside notes that search and Ask find: calendar events, tasks, contacts and module records. */
const ICONS: Record<string, LucideIcon> = {
  event: CalendarDays,
  calendar: CalendarDays,
  spending: Receipt,
  task: ListChecks,
  reminder: BellRing,
  contact: Contact,
  transaction: Receipt,
  goal: PiggyBank,
  habit: Repeat,
  plant: Flower2,
  trip: Luggage,
  meal: UtensilsCrossed,
}

const LABELS: Record<string, string> = {
  event: 'Calendar',
  calendar: 'Calendar',
  spending: 'Money',
  task: 'Task',
  reminder: 'Reminder',
  contact: 'Contact',
  transaction: 'Money',
  goal: 'Savings goal',
  habit: 'Habit',
  plant: 'Plant',
  trip: 'Trip',
  meal: 'Meal plan',
}

/** The records a search finds. With no connection, the contacts kept on this device. */
export function useFoundRecords(q: string, enabled: boolean, keepPrevious = false) {
  const qc = useQueryClient()
  const away = useReach() !== 'ok'
  const found = useQuery({
    queryKey: ['search-records', q],
    queryFn: ({ signal }) => api.searchRecords(q, signal),
    enabled,
    placeholderData: keepPrevious ? keepPreviousData : undefined,
    staleTime: 60_000,
  })
  if (!away || !enabled) return { records: found.data ?? [], isFetching: found.isFetching, isPlaceholderData: found.isPlaceholderData }
  return { records: (keptPeople(qc, q) ?? []).map(contactRecord), isFetching: false, isPlaceholderData: false }
}

const contactRecord = (c: Person): FoundRecord => ({
  kind: 'contact',
  id: c.id,
  title: nameOf(c),
  date: null,
  link: contactPage(c.id),
  score: 1,
})

export const recordIcon = (kind: string): LucideIcon => ICONS[kind] ?? Leaf
export const recordLabel = (kind: string): string => LABELS[kind] ?? 'Record'

/** Open a record: over this page (a contact, an event), at a page in Harbour, or in the browser. */
export function openRecord(link: string | null | undefined, navigate: (to: string) => void) {
  if (!link || openInside(link)) return
  if (/^https?:/i.test(link)) window.open(link, '_blank', 'noopener,noreferrer')
  else navigate(link)
}

/** A record's date for a list: a plain day as a day ("Today", "2 Nov"), never as midnight. */
export function recordDate(value: string): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return smartDate(value)
  const d = new Date(`${value}T12:00:00`)
  return isToday(d) ? 'Today' : smartDate(d.toISOString())
}
