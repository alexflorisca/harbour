import { format, isToday, isTomorrow, parseISO, startOfWeek } from 'date-fns'

/** How many weeks the month view shows. */
export const WEEKS = 6
/** How many days before the selected one the day view loads. */
export const DAYS_BEFORE = 3
export const iso = (d: Date) => format(d, 'yyyy-MM-dd')
export const monday = (d: Date) => startOfWeek(d, { weekStartsOn: 1 })
export const sameMonth = (a: string, b: string) => a.slice(0, 7) === b.slice(0, 7)
export const dayName = (day: string) => {
  const d = parseISO(day)
  return isToday(d) ? 'Today' : isTomorrow(d) ? 'Tomorrow' : format(d, 'EEEE')
}
export const hhmm = (m: number) => `${String(Math.floor(m / 60) % 24).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`
/** A free stretch's start, rounded up to the quarter hour. */
export const quarter = (t: Date) => hhmm(Math.ceil((t.getHours() * 60 + t.getMinutes()) / 15) * 15)
