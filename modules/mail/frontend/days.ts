import { differenceInCalendarDays, format, parseISO } from 'date-fns'
import { saysYear } from '@/lib/year'
import type { Inbox, Thread } from './api'

export interface Day {
  label: string
  threads: Thread[]
  /** Its rows say a date rather than a time, since the heading covers many days. */
  dated: boolean
}

/** Everyone who wrote, whether or not they had before: all the mail that isn't a newsletter, a receipt or kept for later. */
export const wrote = (v: Inbox): Thread[] =>
  [...(v.important ?? []), ...(v.new ?? [])].sort((a, b) => new Date(b.at).getTime() - new Date(a.at).getTime())

/** How many conversations the page lists from the inbox, of every kind. Mail put off until a day is out of it until then. */
export const listed = (v: Inbox) =>
  [v.later, v.important, v.new, v.feed, v.promo, v.paper].reduce((n, threads) => n + (threads?.length ?? 0), 0)

/** From how many conversations the letterbox shows one more letter. Close together near zero, so that the last few count. */
const LETTERS = [1, 3, 6, 12, 25]

/**
 * How many letters look out of the letterbox (`Letterbox`), from none to five: the more that isn't archived,
 * the more. Read mail from over a month ago isn't listed, but is still in the inbox.
 */
export const envelopes = (v: Inbox) => {
  const all = listed(v) + (v.dealt_with?.older ?? 0)
  return LETTERS.filter((from) => all >= from).length
}

/** Whether there's nothing to list, once all of it has been read in. */
export const isClear = (v: Inbox) => !!v.refreshed_at && !v.pending && !listed(v)

/** Emails nobody answered, back on the page. */
export const unanswered = (v: Inbox) => (v.nudges ?? []).filter((n) => n.due)

/** Reminders whose day is still to come. */
export const waitingNudges = (v: Inbox) => (v.nudges ?? []).filter((n) => !n.due)

/** Mail under the day it came: today, yesterday, the weekdays before that, and then everything earlier. */
export function byDay(threads: Thread[], now = new Date()): Day[] {
  const days: Day[] = []
  for (const t of threads) {
    const ago = differenceInCalendarDays(now, new Date(t.at))
    const label = ago <= 0 ? 'Today' : ago === 1 ? 'Yesterday' : ago < 7 ? format(new Date(t.at), 'EEEE') : 'Earlier'
    const last = days.at(-1)
    if (last?.label === label) last.threads.push(t)
    else days.push({ label, threads: [t], dated: ago >= 7 })
  }
  return days
}

/** When a conversation was last written in, less what its heading says. */
export const whenOf = (at: string, dated: boolean) => {
  const d = new Date(at)
  return format(d, !dated ? 'HH:mm' : saysYear(d) ? 'd MMM yyyy' : 'd MMM')
}

/** Until when an offer lasts: "Ends today", "Ends Sunday", "Ends 4 Jan", "Ended 4 Jan". */
export function endsWords(day: string, now = new Date()) {
  const d = parseISO(day)
  const left = differenceInCalendarDays(d, now)
  if (left < 0) return `Ended ${format(d, 'd MMM')}`
  return `Ends ${left === 0 ? 'today' : left === 1 ? 'tomorrow' : format(d, left < 7 ? 'EEEE' : 'd MMM')}`
}
