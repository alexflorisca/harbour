import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import {
  AlignLeft,
  AudioLines,
  CalendarPlus,
  CalendarDays,
  ExternalLink,
  FileText,
  MapPin,
  Mic,
  MinusCircle,
  Paperclip,
  Pencil,
  Repeat,
  Trash2,
  Users,
  Video,
  X,
  type LucideIcon,
} from 'lucide-react'
import { Fragment, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api as app, ApiError, type CalendarEvent } from '@/api'
import { Beside, useBeside } from '@/components/Beside'
import Loading from '@/components/Loading'
import { PlaceholderRows } from '@/components/Placeholder'
import { conversation, EmailCards, RelatedFiles, RelatedNotes, RelatedPeople, RelatedTasks } from '@/components/Related'
import Sheet from '@/components/Sheet'
import SheetHeader from '@/components/SheetHeader'
import { PhoneLinks, TextLinks } from '@/components/TextLinks'
import { useWhichCalendar } from '@/components/WhichCalendar'
import { contactPage, usePersonMail } from '@/lib/people'
import { useAskToNotify } from '@/lib/meetingNotices'
import { aboutToStart, startMeeting, startsAlone } from '@/lib/meetings'
import { openInside } from '@/lib/openLink'
import { phonesIn } from '@/lib/phones'
import { useLostTouch } from '@/lib/reach'
import { showError } from '@/lib/showError'
import { api, type Answer, type EventDetails } from './api'
import { eventKey, isOver, knownEvent, useChanges } from './changes'
import Confirm from './Confirm'
import EventForm from './EventForm'
import EventPicture from './EventPicture'
import Going from './Going'
import { saidMoved } from './moved'
import { answered, callName, placeLink, shortAddress, soon, whenWords } from './words'

/** An open event: read it, join its call, answer it, change it or delete it. */
export default function EventSheet({ id, account = '', onClose }: { id: string; account?: string; onClose: () => void }) {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 60_000)
    return () => clearInterval(t)
  }, [])
  const qc = useQueryClient()
  const changes = useChanges()
  const key = { id, account_id: account }
  const lostTouch = useLostTouch() !== 'ok'
  const full = useQuery({
    queryKey: eventKey(key),
    queryFn: () => api.event(key),
    staleTime: 30_000,
    // An event that's gone won't come back by asking again.
    retry: (count, err) => !(err instanceof ApiError) && count < 2,
  })
  const [known] = useState(() => knownEvent(qc, id, account))
  const [doing, setDoing] = useState<'edit' | 'delete' | Answer | null>(null)
  const gone = full.error instanceof ApiError && full.error.status === 404
  // Until the details have been read again, the day it was opened from may know better what has changed.
  const newer = known?.updated && full.data?.updated && known.updated > full.data.updated ? known : undefined
  const e: CalendarEvent | undefined = gone ? undefined : (newer ?? full.data ?? known)
  const d = full.data

  if (doing === 'edit' && d) return <EventForm event={d} onClose={() => setDoing(null)} onSaved={saidMoved} onDone={onClose} />

  if (e && doing === 'delete')
    return (
      <Confirm
        event={e}
        title={e.editable ? `Delete “${e.title}”?` : `Remove “${e.title}”?`}
        body={
          e.reminder_id
            ? 'Its emails stay where they are.'
            : e.editable
              ? 'It’s deleted from Google Calendar too.'
              : 'It’s taken out of your calendar. Others still have it.'
        }
        action={e.editable ? 'Delete' : 'Remove'}
        danger
        scopes={e.editable ? undefined : ['this', 'all']}
        tells={!!e.editable && !!e.guests}
        onClose={() => setDoing(null)}
        onConfirm={async (scope, tell) => {
          if (await changes.remove(e, scope, tell)) onClose()
          else setDoing(null)
        }}
      />
    )

  if (e && doing && doing !== 'edit' && doing !== 'delete')
    return (
      <Confirm
        event={e}
        title={
          {
            yes: 'Say yes to which ones?',
            maybe: 'Say maybe to which ones?',
            no: 'Say no to which ones?',
          }[doing]
        }
        action="Send answer"
        scopes={['this', 'all']}
        tells={false}
        onClose={() => setDoing(null)}
        onConfirm={async (scope) => {
          await changes.answer(e, doing, scope === 'all' ? 'all' : 'this')
          setDoing(null)
        }}
      />
    )

  const canDelete = !!e && (e.editable || !!e.reminder_id || (!!d && d.my_answer !== null))
  return (
    <Sheet label={e?.title ?? 'Event'} onClose={onClose} size="card" bare>
      {e ? (
        <>
          {/* Behind the grab handle, up to the sheet's rounded top. */}
          <div className="relative -mt-[1.6875rem] h-32 shrink-0 overflow-hidden rounded-t-3xl sm:aspect-[448/120] sm:h-auto md:mt-0 md:rounded-t-2xl short:aspect-auto short:h-30">
            <EventPicture event={e} />
            <div className="absolute top-4 right-4 flex gap-1.5 md:top-3 md:right-3">
              {e.editable && <Round icon={Pencil} label="Edit" onClick={() => setDoing('edit')} disabled={!d} />}
              {canDelete && <Round icon={Trash2} label={e.editable ? 'Delete' : 'Remove'} onClick={() => setDoing('delete')} />}
              <Round icon={X} label="Close" onClick={onClose} />
            </div>
          </div>
          {/* What scrolls away fades into the picture's water, rather than being cut off at its edge. */}
          <div className="min-h-0 overflow-y-auto overscroll-contain [mask-image:linear-gradient(to_bottom,transparent,#000_1rem)] px-5 pt-4 pb-5 md:px-7 md:pb-7">
            <Beside about={`event:${e.id}`}>
              <Body
                event={e}
                details={d}
                loading={full.isLoading && full.fetchStatus === 'fetching'}
                now={now}
                onAnswer={(a) => (e.repeats ? setDoing(a) : void changes.answer(e, a, 'this'))}
                onToGoogle={async (account) => {
                  await changes.toGoogle(e, account)
                  toast.success('Added to Google Calendar')
                  onClose()
                }}
              />
            </Beside>
            {!d && full.fetchStatus === 'paused' && lostTouch && <p className="mt-4 text-sm text-muted">The rest shows once you’re back online.</p>}
            {!d && full.isError && <p className="mt-4 text-sm text-muted">Couldn’t load the rest of this event.</p>}
          </div>
        </>
      ) : (
        <div className="px-5 pb-5 md:pt-5">
          {gone ? (
            <>
              <SheetHeader title="This event is gone" onClose={onClose} />
              <p className="mt-1 text-sm text-muted">It isn’t in your calendar any more.</p>
            </>
          ) : (
            <>
              <SheetHeader title={full.isError ? 'Event' : 'Opening…'} onClose={onClose} />
              <Loading query={full} what="this event" rows={3} className="mt-4" />
            </>
          )}
        </div>
      )}
    </Sheet>
  )
}

function Body({
  event: e,
  details: d,
  loading,
  now,
  onAnswer,
  onToGoogle,
}: {
  event: CalendarEvent
  details?: EventDetails
  loading: boolean
  now: Date
  onAnswer: (a: Answer) => void
  /** For a booking that Google Calendar doesn't have. */
  onToGoogle: (account?: string) => Promise<void>
}) {
  const navigate = useNavigate()
  const which = useWhichCalendar()
  const [unasked, askToNotify] = useAskToNotify()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: app.capabilities })
  const qc = useQueryClient()
  const plans = useQuery({ queryKey: ['meetings', 'planned'], queryFn: app.meetingsPlanned, enabled: !!e.call_url })
  const planned = !!plans.data?.events.includes(e.id)
  const near = aboutToStart(e, now.getTime())
  const plan = useMutation({
    mutationFn: (on: boolean) => app.planMeeting(e.id, on),
    onSuccess: (data) => {
      qc.setQueryData(['meetings', 'planned'], data)
      void qc.invalidateQueries({ queryKey: ['meetings'] })
    },
    onError: showError,
  })
  const [adding, setAdding] = useState(false)
  const [refused, setRefused] = useState<Error | null>(null)
  const toGoogle = async (account?: string) => {
    setAdding(true)
    setRefused(null)
    try {
      await onToGoogle(account)
    } catch (err) {
      setRefused(err as Error)
    }
    setAdding(false)
  }
  const { main, detail } = whenWords(e, now)
  const wait = soon(e, now)
  const call = callName(e.call_url)
  const over = isOver(e, now)
  const location = (d ?? e).location?.trim()
  // A place that is only the call's address is the button already.
  const place = location && !(call && callName(location)) ? location : null
  const ring = !!place && phonesIn(place).length > 0
  const people = answered(d?.people ?? [])
  const { named = [], tasks = [], notes = [], mail, organisations = [], emails = [], files = [] } = d?.related ?? {}
  const Mail = usePersonMail()
  const fromNote = d?.source?.link.startsWith('/') ? d.source : null
  const fromEmail = fromNote ? null : d?.source
  const shown = [...emails.map((x) => x.link), ...(fromEmail ? [fromEmail.link] : [])].map(conversation)
  // An email is there once, on its card.
  const others = notes.filter((n) => !n.email || !shown.includes(conversation(n.email.link)))

  return (
    <>
      <h2 className="section-title break-words">
        <TextLinks text={e.title} />
      </h2>
      <p className="mt-2 flex flex-wrap items-baseline gap-x-2 text-[0.9375rem] font-medium tabular-nums">
        {main}
        {wait && <span className="text-sm text-accent">{wait}</span>}
      </p>
      <p className="mt-0.5 text-sm text-muted">{detail}</p>

      {call && !over && (
        <div className="mt-4 flex flex-wrap gap-2">
          <a href={e.call_url!} target="_blank" rel="noopener noreferrer" className="btn-primary flex-1">
            <Video size={16} /> Join {call}
          </a>
          {caps.data?.transcription && (!planned || near) && (
            <button onClick={() => (near ? startMeeting(e, true) : plan.mutate(true))} disabled={plan.isPending} className="btn-soft flex-1">
              <Mic size={16} /> Transcribe
            </button>
          )}
        </div>
      )}
      {planned && !over && (
        <div role="status" className="mt-3 flex items-start gap-3 rounded-xl bg-accent-soft px-3 py-2.5 text-sm">
          <AudioLines size={16} className="mt-0.5 shrink-0 text-accent" aria-hidden />
          <p className="min-w-0 flex-1">
            <span className="font-medium">Transcribed when it starts.</span>{' '}
            {startsAlone
              ? 'Keep Harbour running and this Mac awake and unlocked then. Otherwise it starts once they are.'
              : 'The Harbour app on your Mac does it, if it’s running and the Mac is awake and unlocked. A phone or a browser can’t start by itself, so there you’re asked.'}
          </p>
          <button onClick={() => plan.mutate(false)} disabled={plan.isPending} className="btn-fix">
            Cancel
          </button>
        </div>
      )}
      {planned && over && d && !d.note && (
        <p className="mt-3 text-sm text-muted">This was to be transcribed, but there’s no recording. Harbour has to be running on a Mac that’s awake and unlocked.</p>
      )}
      {call && !over && !planned && caps.data?.transcription && unasked && (
        <p className="mt-2 text-xs text-muted">
          Harbour can offer this a minute before each meeting.{' '}
          <button onClick={() => void askToNotify()} className="font-medium text-accent hover:underline">
            Turn on notifications
          </button>
        </p>
      )}

      {d?.my_answer && !over && <Going answer={d.my_answer} onAnswer={onAnswer} className="mt-4" />}

      <div className="mt-5 space-y-4 empty:hidden">
        {place && (
          <Fact icon={MapPin}>
            {/* A number to ring is tapped by itself, so it can't be part of the link to the map. */}
            {ring && (
              <span className="block break-words whitespace-pre-line">
                <PhoneLinks text={place} />
              </span>
            )}
            <a href={placeLink(place)} target="_blank" rel="noopener noreferrer" className="group block">
              {!ring && <span className="block break-words whitespace-pre-line">{shortAddress(place)}</span>}
              <span className="text-xs font-medium text-accent group-hover:underline">
                {/^https?:/i.test(place) ? 'Open the page' : 'Open the map'}
              </span>
            </a>
          </Fact>
        )}
        {e.repeats && <Fact icon={Repeat}>Repeats</Fact>}
        {(people.length > 0 || named.length > 0) && (
          <Fact icon={Users}>
            <div className="space-y-1.5">
              {named.length > 0 && <Names people={named} guessed />}
              {people.map((g) => (
                <Names
                  key={g.label}
                  label={g.label}
                  people={g.people.map((p) => ({
                    id: p.email && `mail:${p.email}`,
                    name: p.name,
                  }))}
                />
              ))}
            </div>
            {d?.invited_by && <p className="mt-1.5 text-xs text-muted">Invited by {d.invited_by}</p>}
          </Fact>
        )}
        {d?.note && (
          <Fact icon={FileText}>
            <button onClick={() => openInside(`/?item=${d.note!.id}`)} className="text-left font-medium text-accent hover:underline">
              Notes from this meeting
            </button>
          </Fact>
        )}
        {fromNote && (
          <Fact icon={FileText}>
            <button
              onClick={() => openInside(fromNote.link) || navigate(fromNote.link)}
              className="text-left font-medium break-words text-accent hover:underline"
            >
              {fromNote.title || 'The note it came from'}
            </button>
          </Fact>
        )}
        {!!d?.notes.length && (
          <Fact icon={AlignLeft}>
            <Folded>
              {d.notes.map((p, i) => (p.href ? <NoteLink key={i} text={p.text} href={p.href} /> : <PhoneLinks key={i} text={p.text} />))}
            </Folded>
          </Fact>
        )}
        {!!d?.files.length && (
          <Fact icon={Paperclip}>
            <ul className="space-y-1">
              {d.files.map((f) => (
                <li key={f.link}>
                  <a href={f.link} target="_blank" rel="noopener noreferrer" className="break-words text-accent hover:underline">
                    {f.title}
                  </a>
                </li>
              ))}
            </ul>
          </Fact>
        )}
        {d?.calendar && <Fact icon={CalendarDays}>{d.calendar}</Fact>}
        {e.reminder_id && d && !d.link && which.connected && (
          <Fact icon={CalendarPlus}>
            <button
              disabled={adding}
              onClick={(x) => which.choose(x.currentTarget, toGoogle)}
              className="text-accent hover:underline disabled:opacity-50"
            >
              Add to Google Calendar
            </button>
            {which.menu}
            {refused && (
              <p role="alert" className="mt-1 text-sm text-muted">
                {refused instanceof ApiError && refused.status === 403 ? (
                  <>
                    Google needs you to allow this again.{' '}
                    <button onClick={() => navigate('/settings?tab=connections')} className="font-medium text-accent hover:underline">
                      Reconnect in Settings
                    </button>
                  </>
                ) : (
                  `It wasn’t added. ${refused.message}`
                )}
              </p>
            )}
          </Fact>
        )}
        {/* What can't be changed here can be there. */}
        {d && !d.editable && d.link && (
          <Fact icon={ExternalLink}>
            <a href={d.link} target="_blank" rel="noopener noreferrer" className="text-muted hover:text-ink hover:underline">
              Open in Google Calendar
            </a>
          </Fact>
        )}
      </div>
      <RelatedPeople people={[]} organisations={organisations} />
      <RelatedTasks tasks={tasks} />
      {files.length > 0 ? <RelatedFiles files={files} notes={others} /> : <RelatedNotes notes={others} />}
      <EmailCards emails={emails} madeFrom={fromEmail} />
      {mail && Mail && <Mail name={e.title} emails={mail.addresses} few={MOST_EMAILS} between={mail.between} without={shown} />}
      {loading && <PlaceholderRows rows={2} className="mt-4" />}
    </>
  )
}

function Round({ icon: Icon, label, ...rest }: { icon: LucideIcon; label: string } & React.ComponentProps<'button'>) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className="press tap relative grid size-8 place-items-center rounded-full bg-panel/75 text-muted backdrop-blur-sm transition hover:bg-panel hover:text-ink disabled:opacity-50"
      {...rest}
    >
      <Icon size={15} />
    </button>
  )
}

/** One thing about the event, beside its icon. */
function Fact({ icon: Icon, children }: { icon: LucideIcon; children: ReactNode }) {
  return (
    <div className="flex animate-fade gap-3 text-sm">
      <Icon size={16} className="mt-0.5 shrink-0 text-faint" aria-hidden />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  )
}

const MOST_EMAILS = 3
const MOST_NAMES = 8

/** People, each opening over the event. `guessed` are those the title seems to name, who can turn out to be someone else. */
function Names({ label, people: everyone, guessed }: { label?: string; people: { id: string; name: string }[]; guessed?: boolean }) {
  const beside = useBeside()
  const taking = guessed && beside?.choosing
  const people = guessed ? everyone.filter((p) => !beside?.isGone(`person:${p.id}`)) : everyone
  const [all, setAll] = useState(false)
  const more = people.length - MOST_NAMES
  const shown = all || more < 2 ? people : people.slice(0, MOST_NAMES)
  return (
    <p className="break-words">
      {label && <span className="block text-xs text-muted">{label}</span>}
      {shown.map(({ id, name }, i) => (
        <Fragment key={id || i}>
          {i > 0 && ', '}
          {id ? (
            <button
              data-beside={guessed ? '' : undefined}
              onClick={() => (taking ? beside.take(`person:${id}`) : openInside(contactPage(id)))}
              aria-label={taking ? `Take away ${name}` : undefined}
              className="text-left text-accent hover:underline"
            >
              {taking && <MinusCircle size={14} className="mr-1 inline align-[-2px]" />}
              {name}
            </button>
          ) : (
            name
          )}
        </Fragment>
      ))}
      {shown.length < people.length && (
        <button onClick={() => setAll(true)} className="ml-1 text-accent">
          and {more} more
        </button>
      )}
    </p>
  )
}

function NoteLink({ text, href }: { text: string; href: string }) {
  // A Drive file goes by its name, as it does everywhere.
  if (text === href && /^https?:\/\/(docs|drive)\.google\.com\//i.test(href)) return <TextLinks text={href} />
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
    >
      {shortAddress(text)}
    </a>
  )
}

/** Long notes, such as a dial-in list, show their start until asked for the rest. */
function Folded({ children }: { children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null)
  const [long, setLong] = useState(false)
  const [open, setOpen] = useState(false)
  useLayoutEffect(() => {
    if (box.current) setLong(box.current.scrollHeight > box.current.clientHeight + 24)
  }, [children])
  return (
    <>
      <div
        ref={box}
        className={clsx(
          'leading-relaxed break-words whitespace-pre-line',
          !open && 'max-h-44 overflow-hidden',
          long && !open && '[mask-image:linear-gradient(to_bottom,#000_70%,transparent)]',
        )}
      >
        {children}
      </div>
      {long && (
        <button onClick={() => setOpen(!open)} aria-expanded={open} className="press mt-1 text-xs font-medium text-accent">
          {open ? 'Show less' : 'Show more'}
        </button>
      )}
    </>
  )
}
