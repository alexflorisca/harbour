import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { addDays, differenceInCalendarDays, format, isToday, isTomorrow, isYesterday, parseISO } from 'date-fns'
import {
  AlignLeft,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock,
  MapPin,
  Moon,
  Repeat as RepeatIcon,
  Users,
  Video,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import DatePicker from '@/components/DatePicker'
import Sheet from '@/components/Sheet'
import Tabs from '@/components/Tabs'
import { useWhichCalendar } from '@/components/WhichCalendar'
import * as haptics from '@/lib/haptics'
import { api, type EventDetails, type EventFields, type Repeat, type Scope, type Source } from './api'
import { useChanges } from './changes'
import Confirm, { asks } from './Confirm'
import { hhmm, iso } from './dates'
import Guests, { type Guest } from './Guests'
import { duration, EVENING_STARTS, freeStarts, place } from './shape'
import { callName, notesText, whenOf } from './words'

const toMinutes = (at: string) => Number(at.slice(0, 2)) * 60 + Number(at.slice(3, 5))
const LENGTHS = [30, 60, 90, 120]
const REPEATS: [Repeat, string][] = [
  ['never', 'Never'],
  ['daily', 'Every day'],
  ['weekdays', 'Weekdays'],
  ['weekly', 'Every week'],
  ['fortnightly', 'Every 2 weeks'],
  ['monthly', 'Every month'],
  ['yearly', 'Every year'],
]

/** Where a new event starts: a day, and a time or none for all day. What else is known of it is filled in too. */
export interface Draft {
  day: string
  at: string | null
  title?: string
  minutes?: number
  days?: number
  location?: string
}

function dayLabel(day: string) {
  const d = parseISO(day)
  const name = isToday(d) ? 'Today' : isTomorrow(d) ? 'Tomorrow' : isYesterday(d) ? 'Yesterday' : format(d, 'EEEE')
  return `${name}, ${format(d, 'd MMM')}`
}

/** Everything the form holds. */
interface Values {
  title: string
  day: string
  at: string | null
  minutes: number
  /** How many days an all-day event lasts. */
  days: number
  location: string
  notes: string
  guests: Guest[]
  repeat: Repeat | 'custom'
  until: string | null
  meet: boolean
}

const blank = (d: Draft): Values => ({
  title: '',
  day: d.day,
  at: d.at,
  minutes: 60,
  days: 1,
  location: '',
  notes: '',
  guests: [],
  repeat: 'never',
  until: null,
  meet: false,
})

const filledIn = (d: Draft): Values => ({ ...blank(d), ...d })

function valuesOf(e: EventDetails): Values {
  const when = whenOf(e)
  return {
    title: e.title,
    day: when.day,
    at: when.at,
    minutes: when.minutes ?? 60,
    days: when.last ? differenceInCalendarDays(parseISO(when.last), parseISO(when.day)) + 1 : 1,
    location: e.location ?? '',
    notes: notesText(e.notes),
    guests: e.people.map((p) => ({ name: p.name, email: p.email })),
    repeat: 'never',
    until: null,
    meet: callName(e.call_url) === 'Google Meet',
  }
}

/** What differs between two states of the form, as the server takes it. When it is goes as one, or not at all. */
export function changed(from: Values, to: Values): EventFields {
  const out: EventFields = {}
  if (to.title.trim() !== from.title) out.title = to.title.trim()
  if (to.day !== from.day || to.at !== from.at || (to.at ? to.minutes !== from.minutes : to.days !== from.days))
    Object.assign(out, whenFields(to))
  if (to.location.trim() !== from.location.trim()) out.location = to.location.trim()
  if (to.notes.trim() !== from.notes.trim()) out.notes = to.notes.trim()
  const emails = (v: Values) => v.guests.map((g) => g.email)
  if (emails(to).join() !== emails(from).join()) Object.assign(out, { guests: emails(to), guests_were: emails(from) })
  if (to.repeat !== 'custom' && (to.repeat !== from.repeat || to.until !== from.until)) {
    out.repeat = to.repeat
    out.until = to.repeat === 'never' ? null : to.until
  }
  if (to.meet !== from.meet) out.meet = to.meet
  return out
}

const whenFields = (v: Values) =>
  v.at ? { day: v.day, at: v.at, minutes: v.minutes } : { day: v.day, at: null, last: iso(addDays(parseISO(v.day), v.days - 1)) }

/**
 * A Google Calendar event being added or changed, in a sheet on phones and a small dialog on desktop: what, which day,
 * and when, with a new event's free times offered as one-tap choices and a quiet line if it overlaps something or
 * lands in kept-clear time. The rest (place, guests, repeating, a call, notes) waits behind one line on a new event.
 */
export default function EventForm({
  draft,
  reading,
  source,
  event,
  onClose,
  onSaved,
  onDone = onClose,
}: {
  /** For a new event: where it starts. */
  draft?: Draft
  /** The draft is still being worked out, and may be replaced until something is changed by hand. */
  reading?: boolean
  /** What a new event is made from, kept with it. */
  source?: Source
  /** For one that exists. */
  event?: EventDetails
  onClose: () => void
  /** Saved, on this day. */
  onSaved: (day: string) => void
  /** Closes after saving, where that differs from giving up. */
  onDone?: () => void
}) {
  const changes = useChanges()
  const [from, setFrom] = useState<Values>(() => (event ? valuesOf(event) : blank(draft!)))
  const [v, setV] = useState(() => (event ? from : filledIn(draft!)))
  const [byHand, setByHand] = useState(false)
  const set = (change: Partial<Values>) => {
    setByHand(true)
    setV((old) => ({ ...old, ...change }))
  }
  const [drafted, setDrafted] = useState(draft)
  if (draft && draft !== drafted) {
    setDrafted(draft)
    if (!byHand) {
      setFrom(blank(draft))
      setV(filledIn(draft))
    }
  }
  const [other, setOther] = useState(false)
  const [opened, setMore] = useState(!!event)
  // A place filled in for them has to be seen to be checked.
  const more = opened || !!draft?.location
  const [repeating, setRepeating] = useState(false)
  const [state, setState] = useState<'idle' | 'asking' | 'saving' | 'saved'>('idle')
  const closeTimer = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => () => clearTimeout(closeTimer.current), [])

  // Google keeps how a series repeats apart from each time it happens.
  const rule = useQuery({
    queryKey: ['calendar-repeat', event?.id, event?.account_id],
    queryFn: () => api.repeat(event!),
    enabled: !!event?.repeats,
    gcTime: 0,
  })
  const which = useWhichCalendar()
  const [picked, setPicked] = useState<string>()
  // One picked and since disconnected gives way to the usual one.
  const calendar = which.calendars.find((c) => c.id === picked) ?? which.usual
  const several = which.calendars.length > 1

  const [read, setRead] = useState(false)
  if (rule.data && !read) {
    setRead(true)
    setFrom({ ...from, ...rule.data })
    setV({ ...v, ...rule.data })
  }

  const { day, at, minutes } = v
  const shape = useQuery({ queryKey: ['calendar', 'days', day, 1], queryFn: () => api.days(day, 1), staleTime: 30_000 })
  const d = shape.data?.days[0]
  const suggested = d && !event ? freeStarts(d) : []
  const start = at ? toMinutes(at) : null
  const end = start !== null ? start + minutes : null
  const overlaps =
    d && start !== null && end !== null
      ? place(d)
          .filter((p) => p.event.id !== event?.id && p.from < end && start < p.to)
          // Added from its email, a booking already shows in the calendar as that email's: the same thing, not another.
          .filter((p) => !(source && p.event.item_id && p.from === start))
          .map((p) => p.event.title)
      : []
  const clear = d?.clear ?? []
  const keptClear = clear.includes('day')
    ? 'You kept this day clear.'
    : clear.includes('evening') && end !== null && end > EVENING_STARTS * 60
      ? 'You kept this evening clear.'
      : null

  const fields = changed(from, v)
  const touched = Object.keys(fields).length > 0
  const guests = v.guests.length || from.guests.length

  const save = async (scope: Scope, tell: boolean) => {
    setState('saving')
    const done = await (event
      ? changes.edit(event, fields, scope, tell)
      : changes.add({ ...fields, ...whenFields(v), title: v.title.trim() }, tell, source, several ? calendar?.id : undefined))
    if (!done) return setState('idle')
    haptics.tap()
    setState('saved')
    onSaved(day)
    closeTimer.current = setTimeout(onDone, 900)
  }

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!v.title.trim() || state !== 'idle') return
    if (event && !touched) return onClose()
    if (event ? asks(event) || guests : guests) return setState('asking')
    void save('this', false)
  }

  if (state === 'asking') {
    // How it repeats is the series' business, and one that stops repeating keeps the times gone by.
    const scopes: Scope[] = fields.repeat === 'never' ? ['following'] : fields.repeat ? ['following', 'all'] : ['this', 'following', 'all']
    const about = { ...(event ?? { repeats: false }), guests: v.guests.length || from.guests.length } as EventDetails
    return (
      <Confirm
        event={about}
        title={!event ? 'Invite them now?' : event.repeats && scopes.length > 1 ? 'Change which ones?' : 'Save the changes?'}
        body={fields.repeat === 'never' && event?.repeats ? 'It stops repeating after this one.' : undefined}
        action={event ? 'Save' : 'Add event'}
        scopes={scopes}
        onClose={() => setState('idle')}
        onConfirm={save}
      />
    )
  }

  const custom = at !== null && !suggested.includes(at)
  const time =
    'animate-fade rounded-full bg-accent-soft px-3 py-1.5 text-[0.8125rem] md:text-xs font-medium text-accent tabular-nums focus:outline-none'

  return (
    <Sheet
      label={event ? 'Edit event' : 'New event'}
      onClose={onClose}
      onSubmit={submit}
      swipeToClose={event ? !touched : !byHand || !v.title.trim()}
    >
      <div className="-mx-5 min-h-0 overflow-y-auto overscroll-contain px-5">
        <input
          autoFocus={!event && !source}
          value={v.title}
          onChange={(e) => set({ title: e.target.value })}
          maxLength={200}
          enterKeyHint="done"
          placeholder="What’s happening"
          aria-label="Event"
          className="w-full bg-transparent text-lg font-semibold tracking-tight placeholder:font-medium placeholder:text-faint focus:outline-none"
        />

        {reading && !byHand && <p className="mt-1 animate-fade text-xs text-muted">Looking for the day, time and place…</p>}

        <div className="mt-4 flex flex-wrap items-center gap-1">
          <Step label="Day before" icon={ChevronLeft} onClick={() => set({ day: iso(addDays(parseISO(day), -1)) })} />
          <Day label="Day" value={day} onPick={(to) => set({ day: to })} />
          <Step label="Day after" icon={ChevronRight} onClick={() => set({ day: iso(addDays(parseISO(day), 1)) })} />
          {!at && (
            <span className="flex animate-fade items-center gap-1 text-sm text-muted">
              until
              <Day
                label="Last day"
                value={iso(addDays(parseISO(day), v.days - 1))}
                onPick={(to) => set({ days: Math.max(1, differenceInCalendarDays(parseISO(to), parseISO(day)) + 1) })}
              />
            </span>
          )}
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-1.5" role="group" aria-label="When">
          <button
            type="button"
            onClick={() => {
              setOther(false)
              set({ at: null })
            }}
            aria-pressed={at === null && !other}
            className="pill"
          >
            All day
          </button>
          {suggested.map((t) => (
            <button
              key={`${day}${t}`}
              type="button"
              onClick={() => {
                setOther(false)
                set({ at: t })
              }}
              aria-pressed={at === t}
              className="pill animate-fade tabular-nums"
            >
              {t}
            </button>
          ))}
          {custom || other ? (
            <input
              type="time"
              autoFocus={other}
              value={at ?? ''}
              onChange={(e) => set({ at: e.target.value || null })}
              aria-label="Starts"
              className={time}
            />
          ) : (
            <button type="button" onClick={() => setOther(true)} className="pill">
              {event ? 'Set a time' : 'Other'}
            </button>
          )}
          {at && end !== null && (
            <span className="flex items-center gap-1.5 text-xs text-muted">
              until
              <input
                type="time"
                value={hhmm(end)}
                onChange={(e) => {
                  if (!e.target.value) return
                  // An end before the start is on the next day.
                  const long = toMinutes(e.target.value) - start!
                  set({ minutes: long > 0 ? long : long + 24 * 60 })
                }}
                aria-label="Ends"
                className={time}
              />
              {end > 24 * 60 && 'next day'}
            </span>
          )}
        </div>
        {d && suggested.length > 0 && !at && !other && (
          <p className="mt-2 animate-fade text-xs text-faint">Times shown are when the day is free.</p>
        )}

        {at && (
          <div className="mt-3 w-fit max-w-full animate-fade">
            <Tabs
              label="How long"
              current={String(minutes)}
              tabs={LENGTHS.map((m) => ({ key: String(m), label: duration(m), go: () => set({ minutes: m }) }))}
            />
          </div>
        )}

        {(overlaps.length > 0 || keptClear) && (
          <div className="mt-3 space-y-1">
            {overlaps.length > 0 && (
              <p className="flex animate-fade items-center gap-1.5 text-xs text-muted">
                <Clock size={12} className="shrink-0" />
                <span className="truncate">
                  Overlaps {overlaps.length === 1 ? overlaps[0] : `${overlaps[0]} and ${overlaps.length - 1} more`}
                </span>
              </p>
            )}
            {keptClear && (
              <p className="flex animate-fade items-center gap-1.5 text-xs text-muted">
                <Moon size={12} className="shrink-0" /> {keptClear}
              </p>
            )}
          </div>
        )}

        {more ? (
          <div className="mt-4 animate-fade divide-y divide-line/60 border-t border-line/60">
            <Line icon={MapPin}>
              <input
                value={v.location}
                onChange={(e) => set({ location: e.target.value })}
                maxLength={1000}
                enterKeyHint="done"
                placeholder="Place"
                aria-label="Place"
                className="h-7 w-full bg-transparent text-base outline-none placeholder:text-faint md:text-sm"
              />
            </Line>
            <Line icon={Users}>
              <Guests guests={v.guests} onChange={(g) => set({ guests: g })} />
            </Line>
            <Line icon={RepeatIcon}>
              <button
                type="button"
                onClick={() => setRepeating(!repeating)}
                aria-expanded={repeating}
                disabled={!!event?.repeats && !read}
                className={clsx('press min-h-7 text-left text-sm', v.repeat === 'never' && 'text-faint')}
              >
                {event?.repeats && !read ? 'Repeats' : repeatWords(v)}
              </button>
              {repeating && (
                <div className="mt-1.5 mb-1 animate-fade">
                  <div className="flex flex-wrap gap-1.5" role="group" aria-label="Repeats">
                    {REPEATS.map(([key, label]) => (
                      <button key={key} type="button" onClick={() => set({ repeat: key })} aria-pressed={v.repeat === key} className="pill">
                        {label}
                      </button>
                    ))}
                  </div>
                  {v.repeat !== 'never' && v.repeat !== 'custom' && (
                    <p className="mt-2 flex items-center gap-1 text-sm text-muted">
                      until
                      <Day label="Repeats until" value={v.until ?? ''} none="forever" onPick={(to) => set({ until: to || null })} />
                    </p>
                  )}
                </div>
              )}
            </Line>
            {/* A call on something else (Zoom, Teams) is in the place or the notes. */}
            {(v.meet || from.meet || !event?.call_url) && (
              <Line icon={Video}>
                <label className="flex min-h-7 items-center justify-between text-sm">
                  <span className={clsx(!v.meet && 'text-faint')}>Google Meet call</span>
                  <input type="checkbox" checked={v.meet} onChange={(e) => set({ meet: e.target.checked })} className="size-4" />
                </label>
              </Line>
            )}
            <Line icon={AlignLeft}>
              <textarea
                value={v.notes}
                onChange={(e) => set({ notes: e.target.value })}
                maxLength={8000}
                rows={v.notes ? Math.min(8, v.notes.split('\n').length + 1) : 1}
                placeholder="Notes"
                aria-label="Notes"
                className="block min-h-7 w-full resize-none bg-transparent py-1 text-base leading-snug outline-none placeholder:text-faint md:text-sm"
              />
            </Line>
          </div>
        ) : (
          <button type="button" onClick={() => setMore(true)} className="press tap mt-4 text-sm text-muted hover:text-ink">
            Place, guests, repeat and notes
          </button>
        )}
      </div>

      <div className="mt-5 flex shrink-0 items-center justify-end gap-2">
        {!event &&
          (several && calendar ? (
            <button
              type="button"
              aria-haspopup="menu"
              aria-label={`Calendar: ${calendar.name}`}
              onClick={(e) => which.choose(e.currentTarget, setPicked, calendar.id)}
              className="press tap relative mr-auto flex min-w-0 items-center gap-1 text-left text-xs text-muted hover:text-ink"
            >
              <span className="truncate">
                Adds to <span className="font-medium text-accent">{calendar.name}</span>
              </span>
              <ChevronDown size={12} className="shrink-0 text-accent" />
            </button>
          ) : (
            <span className="mr-auto text-xs text-faint">Adds to Google Calendar</span>
          ))}
        {which.menu}
        <button type="button" onClick={onClose} className="btn-text">
          Cancel
        </button>
        <button type="submit" disabled={!v.title.trim() || state === 'saving' || (!!event && !touched)} className="btn-primary flex">
          {state === 'saved' ? (
            <>
              <Check size={14} strokeWidth={3} className="animate-tick" /> {event ? 'Saved' : 'Added'}
            </>
          ) : event ? (
            'Save'
          ) : (
            'Add event'
          )}
        </button>
      </div>
    </Sheet>
  )
}

function repeatWords(v: Values): string {
  if (v.repeat === 'never') return 'Doesn’t repeat'
  if (v.repeat === 'custom') return 'Repeats in its own way'
  const often = REPEATS.find(([key]) => key === v.repeat)![1]
  return v.until ? `${often} until ${format(parseISO(v.until), 'd MMM yyyy')}` : often
}

function Line({ icon: Icon, children }: { icon: LucideIcon; children: ReactNode }) {
  return (
    <div className="flex gap-3 py-2">
      <Icon size={16} className="mt-1.5 shrink-0 text-faint" aria-hidden />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  )
}

function Step({ label, icon: Icon, onClick }: { label: string; icon: LucideIcon; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      className="press tap grid size-8 place-items-center rounded-full text-muted hover:bg-raised hover:text-ink"
    >
      <Icon size={16} />
    </button>
  )
}

/** A day that opens a month to pick another from. `none` is what it says, and offers, when there is none. */
function Day({ label, value, none, onPick }: { label: string; value: string; none?: string; onPick: (day: string) => void }) {
  const button = useRef<HTMLButtonElement>(null)
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  return (
    <>
      <button
        ref={button}
        type="button"
        aria-label={value ? `${label}: ${dayLabel(value)}` : `${label}: ${none}`}
        onClick={() => setAnchor(anchor ? null : button.current)}
        className="press tap rounded-full px-2 py-1 text-sm font-medium text-ink hover:bg-raised"
      >
        {value ? dayLabel(value) : none}
      </button>
      {anchor && (
        <DatePicker
          anchor={anchor}
          value={value}
          clearLabel={none && value ? 'Forever' : undefined}
          onPick={(to) => {
            setAnchor(null)
            onPick(to)
          }}
          onClose={() => setAnchor(null)}
        />
      )}
    </>
  )
}
