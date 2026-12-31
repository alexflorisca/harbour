import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { parseISO } from 'date-fns'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api as app, ApiError, type CalendarEvent } from '@/api'
import { showError } from '@/lib/showError'
import { api, type Answer, type Day, type Days, type EmailInvitation, type EventDetails, type EventFields, type Scope, type Source } from './api'

const isIt = (e: CalendarEvent) => (other: CalendarEvent) => other.id === e.id && (other.account_id ?? '') === (e.account_id ?? '')

export const eventKey = (e: Pick<CalendarEvent, 'id' | 'account_id'>) => ['calendar', 'event', e.id, e.account_id ?? '']

/** Which calendar the server has now (see `Fresh`). */
export const VERSION = ['calendar-version']

/** An invitation, by the email it came in. */
export const invitationKey = (id: string) => ['calendar', 'invitation', id]

/** An event from whichever page has loaded it, so that it opens at once. */
export function knownEvent(qc: QueryClient, id: string, account: string): CalendarEvent | undefined {
  const it = isIt({ id, account_id: account } as CalendarEvent)
  // The newest copy: a page loaded long ago may still have it as it was.
  const pages = qc.getQueryCache().findAll({ queryKey: ['calendar'] })
  for (const q of pages.sort((a, b) => b.state.dataUpdatedAt - a.state.dataUpdatedAt)) {
    // A trip's page has days too, but with bookings rather than events.
    const data = q.state.data as { events?: CalendarEvent[]; days?: Partial<Day>[] } | undefined
    const found = [...(data?.events ?? []), ...(data?.days ?? []).flatMap((d) => d.events ?? [])].find(it)
    if (found) return found
  }
}

/** Shows an event differently, or not at all, on every day loaded, until the server's answer comes. */
function show(qc: QueryClient, e: CalendarEvent, change: Partial<CalendarEvent> | null) {
  const it = isIt(e)
  const events = (all: CalendarEvent[]) => (change ? all.map((x) => (it(x) ? { ...x, ...change } : x)) : all.filter((x) => !it(x)))
  qc.setQueriesData<Days>(
    { queryKey: ['calendar', 'days'] },
    (d) => d && { ...d, days: d.days.map((x) => ({ ...x, events: events(x.events) })) },
  )
  qc.setQueriesData<{ events: CalendarEvent[] }>({ queryKey: ['calendar', 'today'] }, (d) => d && { ...d, events: events(d.events) })
}

/** Adding, changing, answering and deleting events, with every page that shows them kept in step. Each says whether
 * it was done; when it wasn't, why has been shown. */
export function useChanges() {
  const qc = useQueryClient()
  const navigate = useNavigate()

  const refresh = async () => {
    // Days asked for before the change would arrive after it, looking new.
    await qc.cancelQueries({ queryKey: ['calendar'] })
    await Promise.all([
      qc.invalidateQueries({ queryKey: ['calendar'] }),
      qc.invalidateQueries({ queryKey: ['meetings'] }),
      qc.invalidateQueries({ queryKey: ['search-records'] }),
      qc.invalidateQueries({ queryKey: ['reminders'] }),
      qc.invalidateQueries({ queryKey: ['brief'] }),
      // Which calendar the next new event starts on.
      qc.invalidateQueries({ queryKey: ['capabilities'] }),
      qc.invalidateQueries({ queryKey: VERSION }),
    ])
  }

  const attempt = async (send: () => Promise<unknown>) => {
    try {
      await send()
      return true
    } catch (err) {
      if (err instanceof ApiError && err.status === 403)
        toast.error('Reconnect Google to change your calendar.', {
          action: { label: 'Settings', onClick: () => navigate('/settings?tab=connections') },
        })
      else showError(err)
      return false
    } finally {
      void refresh()
    }
  }

  return {
    add: (fields: EventFields, tell: boolean, source?: Source, account?: string) =>
      attempt(() => api.addEvent(fields, tell, source, account)),
    edit: (e: CalendarEvent, fields: EventFields, scope: Scope, tell: boolean) => attempt(() => api.editEvent(e, fields, scope, tell)),
    remove: async (e: CalendarEvent, scope: Scope, tell: boolean) => {
      // A booking from an email is Harbour's own, kept as a reminder.
      const done = await attempt(() => (e.reminder_id ? app.deleteReminder(e.reminder_id) : api.deleteEvent(e, scope, tell)))
      if (done) {
        show(qc, e, null)
        qc.removeQueries({ queryKey: eventKey(e) })
      }
      return done
    },
    /** Adds a booking found in an email to Google Calendar, whose event then shows instead. Throws when it couldn't,
     * for the sheet to say why beside the button. */
    toGoogle: async (e: CalendarEvent, account?: string) => {
      await app.reminderToCalendar(e.reminder_id!, account)
      void refresh()
    },
    answer: (e: CalendarEvent, answer: Answer, scope: 'this' | 'all') => {
      qc.setQueryData<EventDetails>(eventKey(e), (d) => d && { ...d, my_answer: answer })
      return attempt(() => api.answer(e, answer, scope))
    },
    /** Answers an invitation from its email, which adds it to the calendar if it isn't there. */
    answerInvitation: (id: string, calendar: string, account: string, answer: Answer, note?: string) => {
      qc.setQueryData<EmailInvitation | null>(invitationKey(id), (d) => d && { ...d, my_answer: answer, my_note: note ?? d.my_note })
      return attempt(() => api.answerInvitation(calendar, account, answer, note))
    },
    /** Moves an event on the days at once, then for real. */
    move: (e: CalendarEvent, to: { start: string; end: string }, fields: EventFields, scope: Scope, tell: boolean) => {
      // Said in the event's own terms, so the days sort and draw it as they will the server's answer.
      show(qc, e, to)
      return attempt(() => api.editEvent(e, fields, scope, tell))
    },
  }
}

/** Whether an event is over. */
export const isOver = (e: CalendarEvent, now: Date) => parseISO(e.end) <= now
