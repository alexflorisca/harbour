import { useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { format, isToday, parseISO } from 'date-fns'
import {
  BedDouble,
  CalendarDays,
  Car,
  ChevronDown,
  Copy,
  FilePlus2,
  Link2,
  Luggage,
  Mail,
  Paperclip,
  Pencil,
  Plane,
  Plus,
  Ticket,
  TrainFront,
  UtensilsCrossed,
  X,
  type LucideIcon,
} from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api as core, ApiError, emailAttachmentUrl } from '@/api'
import Card from '@/components/Card'
import { EmptyState } from '@/components/EmptyState'
import Loading from '@/components/Loading'
import NoteLinkPicker from '@/components/NoteLinkPicker'
import BackLink from '@/components/BackLink'
import { ToolButton } from '@/components/item/parts'
import PageSheet from '@/components/PageSheet'
import PageHeader, { HeaderButton } from '@/components/PageHeader'
import { useAddHere } from '@/lib/addHere'
import { ItemGlyph, plural } from '@/lib/format'
import { useScrolledHairline } from '@/lib/scrolled'
import { showError } from '@/lib/showError'
import { openDays, place } from './agenda'
import { api, type TripEntry, type TripNote, type TripPage as Page } from './api'
import Crossing from './Crossing'
import { dayName, iso } from './dates'
import EventLink from './EventLink'
import { tripKey } from './offline'
import TripForm from './TripForm'
import { nights, tripDays, tripPage, tripShare, tripWait } from './tripWords'
import { copyText } from '@/lib/copy'

const ICONS: Record<TripEntry['kind'], LucideIcon> = {
  flight: Plane,
  train: TrainFront,
  stay: BedDouble,
  car: Car,
  table: UtensilsCrossed,
  tickets: Ticket,
  event: CalendarDays,
}

/** One trip, for its page and for opening over another: how far off it is, everything booked for it day by day, and the notes that go with it. */
function useTrip(id: string) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  // Always asked for again on opening: what's on it changes elsewhere, such as in a note just written for it.
  const trip = useQuery({ queryKey: tripKey(id), queryFn: () => api.trip(id), retry: false, refetchOnMount: 'always' })
  const [editing, setEditing] = useState(false)
  const [picking, setPicking] = useState(false)
  const t = trip.data
  const now = new Date()

  /** Shows a change at once, sends it, and puts things right if it fails. */
  const change = async (show: (p: Page) => Page, send: () => Promise<unknown>) => {
    await qc.cancelQueries({ queryKey: tripKey(id) })
    qc.setQueryData<Page>(tripKey(id), (p) => p && show(p))
    try {
      await send()
    } catch (e) {
      showError(e)
    }
    void qc.invalidateQueries({ queryKey: tripKey(id) })
  }
  const without = (list: TripNote[], n: Pick<TripNote, 'id'>) => list.filter((x) => x.id !== n.id)
  const addNote = (n: TripNote) =>
    change(
      (p) => ({ ...p, notes: [...without(p.notes, n), n], mentions: without(p.mentions, n) }),
      () => api.tripNote(id, n.id, true),
    )
  const takeNote = (n: TripNote) =>
    change(
      (p) => ({ ...p, notes: without(p.notes, n) }),
      () => api.tripNote(id, n.id, false),
    )
  const leaveOut = (e: TripEntry) => {
    void change(
      (p) => ({
        ...p,
        days: p.days.map((d) => ({ ...d, entries: d.entries.filter((x) => x.key !== e.key) })),
        left_out: [...p.left_out, e],
      }),
      () => api.tripLeaveOut(id, e.key, true),
    )
    toast(`Left out ${e.title}. It’s still in the calendar.`, { action: { label: 'Undo', onClick: () => void putBack([e]) } })
  }
  const putBack = (entries: TripEntry[]) =>
    change(
      (p) => p,
      () => Promise.all(entries.map((e) => api.tripLeaveOut(id, e.key, false))),
    )

  const newNote = async () => {
    try {
      const note = await core.createNote({})
      qc.setQueryData(['item', note.id], note)
      await api.tripNote(id, note.id, true)
      void qc.invalidateQueries({ queryKey: ['items'] })
      navigate(`/?item=${note.id}&focus=1`)
    } catch (e) {
      showError(e)
    }
  }

  const gone = trip.error instanceof ApiError && trip.error.status === 404
  const body = (
    <>
      {!gone && <Loading query={trip} what="this trip" />}
      {gone && !t && (
        <EmptyState
          icon={<Luggage size={22} />}
          title="This trip isn’t here"
          action={
            <Link to="/trips" className="press text-sm font-medium text-accent">
              See all trips
            </Link>
          }
        >
          {(trip.error as Error).message}
        </EmptyState>
      )}
      {t && (
        <>
          <div className="-mx-4 md:mx-0">
            <Crossing share={tripShare(t, now)} />
          </div>
          <div className="mt-1 animate-enter">
            <p className="text-lg font-medium">
              {iso(now) < t.first ? `${tripWait(t, now)}, ${nights(t)}` : tripWait(t, now) || nights(t)}
            </p>
            <p className="text-sm text-muted">{tripDays(t, now)}</p>
          </div>
          {t.error && (
            <p className="mt-3 text-sm text-muted">
              Couldn’t reach Google Calendar, so {t.kept ? 'recent changes may be missing' : 'only emailed bookings show'}.
            </p>
          )}

          <Days trip={t} now={now} onLeaveOut={leaveOut} />
          {t.left_out.length > 0 && (
            <p className="mt-1 mb-4 text-sm text-muted">
              {plural(t.left_out.length, 'thing')} left out.{' '}
              <button onClick={() => void putBack(t.left_out)} className="press font-medium text-accent">
                Put back
              </button>
            </p>
          )}

          <Card title="Notes" className="mt-5">
            <ul className="divide-y divide-line/60">
              {t.notes.map((n) => (
                <NoteRow key={n.id} note={n}>
                  <Quiet icon={X} label={`Take ${n.title || 'this note'} off the trip`} onClick={() => void takeNote(n)} />
                </NoteRow>
              ))}
            </ul>
            <div className="flex flex-wrap gap-x-5 pt-1">
              <CardAction icon={FilePlus2} onClick={() => void newNote()}>
                New note
              </CardAction>
              <CardAction icon={Link2} onClick={() => setPicking(true)}>
                Add a note or file
              </CardAction>
            </div>
          </Card>
          {t.mentions.length > 0 && (
            <Card title={`You’ve also written about ${t.title}`} className="mt-4">
              <ul className="divide-y divide-line/60">
                {t.mentions.map((n) => (
                  <NoteRow key={n.id} note={n}>
                    <button onClick={() => void addNote(n)} aria-label={`Add ${n.title || 'this note'} to the trip`} className="pill">
                      <Plus size={12} /> Add
                    </button>
                  </NoteRow>
                ))}
              </ul>
            </Card>
          )}
        </>
      )}
      {editing && t && <TripForm trip={t} onClose={() => setEditing(false)} />}
      {picking && (
        <NoteLinkPicker
          exclude=""
          onClose={() => setPicking(false)}
          onPick={(i) => {
            setPicking(false)
            void addNote({ id: i.id, title: i.title, icon: i.icon, kind: i.kind, source: i.source, preview: i.preview })
          }}
        />
      )}
    </>
  )
  return { trip: t, body, edit: () => setEditing(true), newNote }
}

export default function TripPage({ id }: { id: string }) {
  const { hairline, onScroll } = useScrolledHairline()
  const { trip: t, body, edit, newNote } = useTrip(id)
  useAddHere('Note', t ? () => void newNote() : null)
  return (
    <main className="flex min-w-0 flex-1 flex-col bg-bg">
      <PageHeader
        title={t?.title ?? 'Trip'}
        icon={Luggage}
        ground="bg"
        hairline={hairline}
        actions={t && <HeaderButton icon={Pencil} title="Edit trip" onClick={edit} />}
      />
      <div className="min-h-0 flex-1 overflow-y-auto" onScroll={onScroll}>
        <div className="mx-auto w-full max-w-2xl px-4 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pt-4 md:pb-8">
          <div className="pb-2">
            <BackLink to="/trips">Trips</BackLink>
          </div>
          {body}
        </div>
      </div>
    </main>
  )
}

/** A trip over whatever led to it. */
export function OpenTrip({ id, onClose }: { id: string; onClose: () => void }) {
  const { trip: t, body, edit } = useTrip(id)
  return (
    <PageSheet
      title={t?.title ?? 'Trip'}
      to={tripPage({ id })}
      actions={t && <ToolButton icon={<Pencil size={15} />} label="Edit trip" onClick={edit} />}
      onClose={onClose}
    >
      {body}
    </PageSheet>
  )
}

/** The trip's days. Days with nothing on them close up into one line, and while it's under way, so do days gone by. */
function Days({ trip: t, now, onLeaveOut }: { trip: Page; now: Date; onLeaveOut: (e: TripEntry) => void }) {
  const [earlier, setEarlier] = useState(false)
  const today = iso(now)
  const gone = today <= t.last ? t.days.filter((d) => d.day < today) : []
  const shown = earlier ? t.days : t.days.slice(gone.length)
  const runs: Page['days'][] = []
  for (const d of shown) {
    const run = runs[runs.length - 1]
    if (!d.entries.length && run && !run[0].entries.length) run.push(d)
    else runs.push([d])
  }

  if (!t.days.some((d) => d.entries.length))
    return <p className="mt-5 text-sm text-muted">Nothing booked yet. Bookings show here once they’re in your email or calendar.</p>
  return (
    <div className="mt-4">
      {gone.length > 0 && (
        <button
          onClick={() => setEarlier(!earlier)}
          aria-expanded={earlier}
          className="press mb-1 flex items-center gap-1 py-1.5 text-sm text-muted hover:text-ink"
        >
          {plural(gone.length, 'earlier day')}
          <ChevronDown size={14} className={clsx('transition-transform duration-300 ease-spring', earlier && 'rotate-180')} />
        </button>
      )}
      {runs.map((run) => {
        const [d] = run
        if (!d.entries.length)
          return (
            <p key={d.day} className="py-2 text-sm text-muted">
              <span className="mr-2 text-ink/80">
                {openDays({ kind: 'open', from: d.day, to: run[run.length - 1].day, days: run.length, during: [] }, now)}
              </span>
              Nothing booked
            </p>
          )
        const date = parseISO(d.day)
        return (
          <section key={d.day} aria-label={format(date, 'EEEE d MMMM')} className="animate-enter pb-3">
            <h2 className="flex items-baseline gap-2 py-2">
              <span className={clsx('section-title', isToday(date) && 'text-accent')}>{dayName(d.day)}</span>
              <span className="text-sm text-muted">{format(date, 'd MMMM')}</span>
            </h2>
            <ul>
              {d.entries.map((e) => (
                <Entry key={e.key} entry={e} onLeaveOut={() => onLeaveOut(e)} />
              ))}
            </ul>
          </section>
        )
      })}
    </div>
  )
}

function Entry({ entry: e, onLeaveOut }: { entry: TripEntry; onLeaveOut: () => void }) {
  const Icon = ICONS[e.kind]
  const at = e.event.all_day ? '' : format(parseISO(e.event.start), 'HH:mm')
  const details = [e.number, place(e.event)].filter(Boolean).join(' · ')
  // The email opens from the title when the calendar doesn't have the booking.
  const email = e.email && !e.event.item_id ? e.email : null
  const copy = async () => {
    if (await copyText(e.ref!)) toast('Reference copied')
  }
  return (
    <li className="group flex gap-3 py-1.5">
      <span className="w-11 shrink-0 pt-0.5 text-right text-sm text-muted tabular-nums">{at}</span>
      <Icon size={17} aria-hidden className="mt-0.5 shrink-0 text-accent" />
      <div className="min-w-0 flex-1">
        <EventLink event={e.event} className="hover:text-accent">
          <span className="line-clamp-2 text-[0.9375rem] font-medium break-words">{e.title}</span>
          {details && <span className="block truncate text-xs text-muted">{details}</span>}
        </EventLink>
        {(e.ref || email || e.files.length > 0) && (
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {e.ref && (
              <Chip icon={Copy} title="Copy the booking reference" onClick={() => void copy()}>
                {e.ref}
              </Chip>
            )}
            {e.files.map((f) => (
              <Chip key={f.message_id + f.part_id} icon={Paperclip} href={emailAttachmentUrl(f.message_id, f.part_id)}>
                {f.filename}
              </Chip>
            ))}
            {email && (
              <Chip icon={Mail} {...(e.email_link ? { href: e.email_link } : { to: `/?item=${email}` })}>
                Email
              </Chip>
            )}
          </div>
        )}
      </div>
      {['event', 'table', 'tickets'].includes(e.kind) && <Quiet icon={X} label={`Leave ${e.title} out of the trip`} onClick={onLeaveOut} />}
    </li>
  )
}

const chip = 'pill max-w-full'

function Chip({
  icon: Icon,
  children,
  title,
  ...go
}: { icon: LucideIcon; children: ReactNode; title?: string } & ({ onClick: () => void } | { href: string } | { to: string })) {
  const body = (
    <>
      <Icon size={12} className="shrink-0" />
      <span className="truncate">{children}</span>
    </>
  )
  if ('to' in go)
    return (
      <Link to={go.to} title={title} className={chip}>
        {body}
      </Link>
    )
  if ('href' in go)
    return (
      <a href={go.href} target="_blank" rel="noreferrer" title={title} className={chip}>
        {body}
      </a>
    )
  return (
    <button onClick={go.onClick} title={title} className={chip}>
      {body}
    </button>
  )
}

/** Taking something off the page: shown once a row has the pointer or focus, and faintly on a touch screen. */
function Quiet({ icon: Icon, label, onClick }: { icon: LucideIcon; label: string; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      aria-label={label}
      title={label}
      className="tap press relative grid size-7 shrink-0 place-items-center rounded-lg text-faint transition hover:text-ink on-hover"
    >
      <Icon size={14} />
    </button>
  )
}

function NoteRow({ note: n, children }: { note: TripNote; children: ReactNode }) {
  return (
    <li className="group flex items-center gap-2 py-2">
      <Link to={`/?item=${n.id}`} className="press min-w-0 flex-1 hover:text-accent">
        <span className="flex items-center gap-1.5">
          {(n.icon || n.source === 'gmail' || n.source === 'drive') && <ItemGlyph item={n} size={13} className="shrink-0 text-faint" />}
          <span className="truncate text-[0.9375rem] font-medium">{n.title || 'Untitled'}</span>
        </span>
        {n.preview && <span className="block truncate text-xs text-muted">{n.preview}</span>}
      </Link>
      {children}
    </li>
  )
}

function CardAction({ icon: Icon, onClick, children }: { icon: LucideIcon; onClick: () => void; children: ReactNode }) {
  return (
    <button onClick={onClick} className="press flex items-center gap-1.5 py-2 text-sm font-medium text-accent">
      <Icon size={14} /> {children}
    </button>
  )
}
