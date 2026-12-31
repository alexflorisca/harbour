import DateField from './DateField'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { Swipe, snoozeDates } from './Swipe'
import { differenceInCalendarDays, format, parseISO } from 'date-fns'
import { Bell, CalendarCheck, CalendarDays, CalendarPlus, Check, Plus, Sparkles, X } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type Reminder } from '../api'
import { DriveText } from './DriveText'
import { TextLinks } from './TextLinks'
import { useWhichCalendar } from './WhichCalendar'
import { itemIcon, itemLabel } from '../lib/format'
import { showError } from '../lib/showError'
import { sayDone } from '../lib/undo'

/** "Today", "Tomorrow", "In 5 days", "3 days ago", or a date further out. */
export function dueLabel(due: string): string {
  const days = differenceInCalendarDays(parseISO(due), new Date())
  if (days === 0) return 'Today'
  if (days === 1) return 'Tomorrow'
  if (days === -1) return 'Yesterday'
  if (days < 0) return `${-days} days ago`
  if (days < 7) return `In ${days} days`
  return format(parseISO(due), days < 300 ? 'EEE d MMM' : 'd MMM yyyy')
}

function dueTone(due: string, done: boolean): string {
  if (done) return 'text-faint line-through'
  const days = differenceInCalendarDays(parseISO(due), new Date())
  // Today stands out; late is said plainly, not in alarm colours.
  return days === 0 ? 'text-accent' : 'text-muted'
}

function useReminderMutations(itemId?: string) {
  const qc = useQueryClient()
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['reminders'] })
    if (itemId) qc.invalidateQueries({ queryKey: ['item', itemId] })
  }
  const shown = () => {
    refresh()
    qc.invalidateQueries({ queryKey: ['brief'] })
  }
  const onError = (e: unknown) => showError(e)
  return {
    // Ticking shows at once and leaves the row where it is (struck through) until the list next loads, so rows
    // don't shift under the finger when several are ticked in a row.
    toggle: useMutation({
      mutationFn: (r: Reminder) => api.updateReminder(r.id, { done: !r.done }),
      onMutate: async (r: Reminder) => {
        await qc.cancelQueries({ queryKey: ['reminders'] })
        qc.setQueriesData<Reminder[]>({ queryKey: ['reminders'] }, (list) =>
          list?.map((x) => (x.id === r.id ? { ...x, done: !r.done } : x)),
        )
      },
      onSuccess: () => {
        qc.invalidateQueries({ queryKey: ['reminders'], refetchType: 'none' })
        qc.invalidateQueries({ queryKey: ['brief'] })
        if (itemId) qc.invalidateQueries({ queryKey: ['item', itemId] })
      },
      onError: (e) => {
        qc.invalidateQueries({ queryKey: ['reminders'] })
        onError(e)
      },
    }),
    snooze: useMutation({
      mutationFn: ({ r, due }: { r: Reminder; due: string }) => api.updateReminder(r.id, { due }),
      onSuccess: (_, { r, due }) => {
        shown()
        sayDone(
          `Moved to ${due === snoozeDates().tomorrow ? 'tomorrow' : format(parseISO(due), 'EEEE d MMMM')}`,
          () => api.updateReminder(r.id, { due: r.due }),
          shown,
        )
      },
      onError,
    }),
    toCalendar: useMutation({
      mutationFn: ({ r, account }: { r: Reminder; account?: string }) => api.reminderToCalendar(r.id, account),
      onSuccess: (r) => {
        refresh()
        // Google's event takes the booking's place wherever the day shows.
        for (const key of ['capabilities', 'calendar', 'brief']) qc.invalidateQueries({ queryKey: [key] })
        toast.success('Added to Google Calendar', {
          action: r.calendar_link ? { label: 'Open', onClick: () => window.open(r.calendar_link!, '_blank') } : undefined,
        })
      },
      onError,
    }),
    remove: useMutation({
      mutationFn: (r: Reminder) => api.deleteReminder(r.id),
      onSuccess: (_, r) => {
        shown()
        // A booking is read from its email, and a new reminder wouldn't be one.
        if (r.event) toast('Booking removed')
        else
          sayDone(
            'Reminder deleted',
            async () => {
              const again = await api.addReminder(r.item_id, r.due, r.text)
              if (r.done) await api.updateReminder(again.id, { done: true })
            },
            shown,
          )
      },
      onError,
    }),
    add: useMutation({
      mutationFn: ({ due, text }: { due: string; text: string }) => api.addReminder(itemId!, due, text),
      onSuccess: refresh,
      onError,
    }),
  }
}

function ReminderRow({ r, itemId, showItem, onOpenItem }: { r: Reminder; itemId?: string; showItem?: boolean; onOpenItem?: () => void }) {
  const { toggle, remove, snooze, toCalendar } = useReminderMutations(itemId ?? r.item_id)
  const which = useWhichCalendar()
  const canAddToCalendar = which.connected && !r.done && !r.calendar_link
  const add = (button: HTMLElement) => which.choose(button, (account) => toCalendar.mutate({ r, account }))
  const { tomorrow, nextWeek } = snoozeDates()
  return (
    <Swipe
      onTick={r.event ? undefined : () => toggle.mutate(r)}
      collapseOnTick={!r.done}
      snooze={
        r.done
          ? undefined
          : [
              { label: 'Tomorrow', onClick: () => snooze.mutate({ r, due: tomorrow }) },
              { label: 'Next week', onClick: () => snooze.mutate({ r, due: nextWeek }) },
              ...(canAddToCalendar ? [{ label: 'Calendar', onClick: add }] : []),
            ]
      }
      className={clsx(
        'group flex gap-2.5 rounded-lg py-1.5 hover:bg-raised/60',
        showItem ? 'items-start px-1 sm:items-center sm:px-2' : 'items-center px-2',
      )}
    >
      {r.event ? (
        // A booking is an event: nothing to tick, it goes once it has happened.
        <CalendarDays size={15} aria-label="Booking" className={clsx('shrink-0 text-faint', showItem && 'mt-1 sm:mt-0')} />
      ) : (
        <button
          onClick={() => {
            toggle.mutate(r)
          }}
          aria-label={r.done ? 'Mark not done' : 'Mark done'}
          className={clsx(
            'press grid size-4.5 shrink-0 place-items-center rounded-full border transition',
            showItem && 'mt-1 sm:mt-0',
            r.done ? 'border-accent bg-accent text-white' : 'border-faint hover:border-accent',
          )}
        >
          {r.done && <Check size={11} strokeWidth={3} className="animate-tick" />}
        </button>
      )}
      <span className={clsx('w-24 shrink-0 text-xs font-medium', showItem && 'hidden sm:block', dueTone(r.due, r.done))} title={r.due}>
        {dueLabel(r.due)}
      </span>
      {showItem && onOpenItem ? (
        // On phones the date moves under the text, leaving the full width for the reminder and its source.
        <button onClick={onOpenItem} className="group/open min-w-0 flex-1 py-0.5 text-left">
          <span className={clsx('line-clamp-2 text-sm group-hover/open:text-accent', r.done && 'text-faint line-through')}>
            <DriveText text={r.text} />
          </span>
          <span className="mt-0.5 flex items-center gap-1 text-xs text-faint">
            <span className={clsx('shrink-0 font-medium sm:hidden', dueTone(r.due, r.done))}>{dueLabel(r.due)} ·</span>
            <ItemIcon r={r} />
            <span className="truncate">{sourceName(r)}</span>
          </span>
        </button>
      ) : (
        <span className={clsx('min-w-0 flex-1 truncate text-sm', r.done && 'text-faint line-through')}>
          <TextLinks text={r.text} />
        </span>
      )}
      {r.source === 'auto' && <Sparkles size={11} className="shrink-0 text-faint" aria-label="Found automatically" />}
      {r.calendar_link ? (
        <a
          href={r.calendar_link}
          target="_blank"
          rel="noreferrer"
          title="In Google Calendar"
          className="shrink-0 rounded-lg p-0.5 text-accent"
        >
          <CalendarCheck size={13} />
        </a>
      ) : (
        canAddToCalendar && (
          <button
            onClick={(e) => add(e.currentTarget)}
            aria-label="Add to Google Calendar"
            title="Add to Google Calendar"
            className="tap hidden shrink-0 rounded-lg p-0.5 text-faint transition hover:text-accent sm:block on-hover"
          >
            <CalendarPlus size={13} />
          </button>
        )
      )}
      <button
        onClick={() => remove.mutate(r)}
        aria-label="Delete reminder"
        className={clsx('shrink-0 rounded-lg p-0.5 text-faint transition hover:text-danger on-hover', showItem && 'hidden sm:block')}
      >
        <X size={13} />
      </button>
      {which.menu}
    </Swipe>
  )
}

/** The item a reminder came from; just "Email" or "Note" when the reminder already quotes its title. */
function sourceName(r: Reminder): string {
  const title = r.item_title?.trim()
  if (title && r.text.toLowerCase().includes(title.toLowerCase())) return itemLabel({ kind: r.item_kind, source: r.item_source })
  return title || 'Untitled'
}

function ItemIcon({ r }: { r: Reminder }) {
  const Icon = itemIcon({ kind: r.item_kind, source: r.item_source })
  return <Icon size={11} className="shrink-0" />
}

/** Reminders attached to one item, with a quick way to add another. */
export function ItemReminders({ itemId, reminders }: { itemId: string; reminders: Reminder[] }) {
  const [adding, setAdding] = useState(false)
  const [due, setDue] = useState('')
  const [text, setText] = useState('')
  const { add } = useReminderMutations(itemId)

  if (!reminders.length && !adding) {
    return (
      <button onClick={() => setAdding(true)} className="tap mt-3 flex items-center gap-1.5 text-xs text-faint hover:text-accent">
        <Bell size={12} /> Add reminder
      </button>
    )
  }
  return (
    <section className="mt-4 rounded-xl border border-line px-2 py-2">
      <div className="flex items-center gap-1.5 px-2 pb-1 text-xs font-medium text-muted">
        <Bell size={12} /> Reminders
        {!adding && (
          <button
            onClick={() => setAdding(true)}
            aria-label="Add reminder"
            className="tap ml-auto rounded-lg p-1 text-faint hover:bg-raised hover:text-ink"
          >
            <Plus size={13} />
          </button>
        )}
      </div>
      <ul>
        {reminders.map((r) => (
          <ReminderRow key={r.id} r={r} itemId={itemId} />
        ))}
      </ul>
      {adding && (
        <form
          className="flex flex-wrap items-center gap-2 px-2 pt-1.5"
          onSubmit={(e) => {
            e.preventDefault()
            if (!due || !text.trim()) return
            add.mutate({ due, text }, { onSuccess: () => (setText(''), setDue(''), setAdding(false)) })
          }}
        >
          <DateField label="Date" value={due} onPick={setDue} className="rounded-lg border border-line bg-panel px-2 py-1 text-sm" />
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => e.key === 'Escape' && (e.preventDefault(), setAdding(false))}
            enterKeyHint="done"
            placeholder="What happens?"
            aria-label="Reminder"
            autoFocus
            className="field field-small min-w-40 flex-1"
          />
          <button type="submit" className="btn-primary btn-small" disabled={!due || !text.trim()}>
            Add
          </button>
          <button type="button" onClick={() => setAdding(false)} className="text-sm text-faint hover:text-ink">
            Cancel
          </button>
        </form>
      )}
    </section>
  )
}
