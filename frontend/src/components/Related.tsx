import { format, parseISO } from 'date-fns'
import clsx from 'clsx'
import { Building2, CalendarDays, Circle, CircleCheck, Mail, MinusCircle, Paperclip, Phone, User, type LucideIcon } from 'lucide-react'
import { isValidElement, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { ListItem, MadeFromEmail, PersonRelated, Task, TaskNeeds } from '../api'
import { eventPage } from '../lib/events'
import { ItemGlyph, smartDate } from '../lib/format'
import { contactPage } from '../lib/people'
import { phoneHref } from '../lib/phones'
import { whenLabel } from '../lib/tasks'
import { useBeside } from './Beside'
import { DriveText } from './DriveText'
import { TaskLinks } from './TaskText'
import { row } from '../lib/rows'

// What goes with the person, event or task that is open: a few of each kind under a small heading, and nothing for a kind
// there is none of.

export function RelatedEvents({ events }: { events: PersonRelated['events'] }) {
  return (
    <Group title="Coming up">
      {events.map((e) => (
        <Row
          key={`${e.account_id}:${e.id}`}
          about={`event:${e.id}`}
          to={eventPage(e)}
          icon={<CalendarDays size={16} />}
          text={e.title}
          note={eventWhen(e)}
        />
      ))}
    </Group>
  )
}

export function RelatedTasks({ tasks }: { tasks: Task[] }) {
  return (
    <Group title="To do">
      {tasks.map((t) => (
        <Row
          key={t.id}
          about={`task:${t.id}`}
          named={t.text}
          to={`/tasks?${new URLSearchParams({ task: t.id })}`}
          icon={<Circle size={16} />}
          text={<TaskLinks task={t} />}
          note={whenLabel(t)}
        />
      ))}
    </Group>
  )
}

/** What was already made from an email, so it isn't made twice. */
export function RelatedMade({ made }: { made: MadeFromEmail }) {
  return (
    <Group title="Made from this email">
      {[
        ...made.tasks.map((t) => (
          <Row
            key={t.id}
            // A finished task has no page of its own.
            to={t.done ? '/tasks' : `/tasks?${new URLSearchParams({ task: t.id })}`}
            icon={t.done ? <CircleCheck size={16} /> : <Circle size={16} />}
            text={t.text}
            note={t.done ? 'Done' : whenLabel(t)}
          />
        )),
        ...made.events.map((e) => (
          <Row key={`${e.account_id}:${e.id}`} to={eventPage(e)} icon={<CalendarDays size={16} />} text={e.title} note={eventWhen(e)} />
        )),
        ...made.receipts.map((r) => (
          <Row key={r.id} to={`/?item=${r.id}`} icon={<ItemGlyph item={r} size={16} />} text={r.title} note="Receipt" />
        )),
      ]}
    </Group>
  )
}

/** Who to ring for a task: people, opened by their name, and the numbers of people and organisations. */
export function RelatedPeople({ people, organisations }: Pick<TaskNeeds, 'people' | 'organisations'>) {
  return (
    <Group title="Get in touch">
      {[
        ...people.map((p) => (
          <Who
            key={p.id}
            about={`person:${p.id}`}
            named={p.name}
            icon={User}
            name={
              <Link {...row()} to={contactPage(p.id)}>
                {p.name}
              </Link>
            }
            phones={p.phones}
          />
        )),
        ...organisations.map((o) => (
          <Who
            key={o.name}
            about={`org:${o.name}`}
            named={o.name}
            icon={Building2}
            name={o.name}
            phones={[o.phone]}
            // It was read from an email, so say which, for anyone who wants to be sure of it.
            from={o.email && <OpenLink to={o.email.link}>From their email, {smartDate(o.email.at)}</OpenLink>}
          />
        )),
      ]}
    </Group>
  )
}

/** `madeFrom` is the email a task was made from, which is part of it and can't be taken away. */
export function RelatedEmails({ emails, madeFrom }: { emails: TaskNeeds['emails']; madeFrom?: string | null }) {
  return (
    <Group title="Emails">
      {emails.map((e) => (
        <Row
          key={e.link}
          about={madeFrom && sameEmail(e.link, madeFrom) ? undefined : `mail:${conversation(e.link)}`}
          to={e.link}
          icon={<Mail size={16} />}
          text={e.title}
          under={e.from}
          note={smartDate(e.at)}
        />
      ))}
    </Group>
  )
}

/** An event's emails, a thin card each that opens the email over the event. `madeFrom` is the one the event was made from,
 * which comes first and can't be taken away. */
export function EmailCards({ emails, madeFrom }: { emails: TaskNeeds['emails']; madeFrom?: { title: string; link: string } | null }) {
  const own = madeFrom && emails.find((e) => sameEmail(e.link, madeFrom.link))
  return (
    <Group title="Emails" cards>
      {[
        ...(madeFrom
          ? [
              <Row
                key={madeFrom.link}
                card
                to={madeFrom.link}
                icon={<Mail size={16} />}
                text={own?.title || madeFrom.title || 'The email it came from'}
                note={own ? smartDate(own.at) : ''}
              />,
            ]
          : []),
        ...emails
          .filter((e) => e !== own)
          .map((e) => (
            <Row
              key={e.link}
              card
              about={`mail:${conversation(e.link)}`}
              to={e.link}
              icon={<Mail size={16} />}
              text={e.title || 'No subject'}
              note={smartDate(e.at)}
            />
          )),
      ]}
    </Group>
  )
}

/** Notes and Drive files, and the documents that came with emails, which open the email. */
export function RelatedFiles({ files, notes }: Pick<TaskNeeds, 'files' | 'notes'>) {
  return (
    <Group title="Notes and files">
      {[
        ...notes.map((n) => <NoteRow key={n.id} about={`item:${n.id}`} note={n} />),
        ...files.map((f) => (
          <Row
            key={f.link + f.title}
            about={`file:${conversation(f.link)}/${f.title}`}
            to={f.link}
            icon={<Paperclip size={16} />}
            text={f.title}
            under={`In an email from ${f.from}`}
            note={smartDate(f.at)}
          />
        )),
      ]}
    </Group>
  )
}

/** `all` is the page with the rest of them, when there are more. */
export function RelatedNotes({ notes, all }: { notes: ListItem[]; all?: string }) {
  return (
    <Group title="Notes" all={all}>
      {notes.map((n) => (
        <NoteRow key={n.id} about={`item:${n.id}`} note={n} />
      ))}
    </Group>
  )
}

function NoteRow({ about, note: n }: { about: string; note: ListItem }) {
  return (
    <Row
      about={about}
      // An email opens over the page, as the Email section shows it.
      to={n.email?.link ?? `/?item=${n.id}`}
      icon={<ItemGlyph item={n} size={16} />}
      text={n.title || 'Untitled'}
      note={smartDate(n.updated_at)}
    />
  )
}

/** The conversation an email's address opens. */
export const conversation = (link: string) => link.split(/\/|\?mail=/).pop()!
/** Links to one conversation can differ in the account they name. */
export const sameEmail = (a: string, b: string) => conversation(a) === conversation(b)

export function eventWhen(e: PersonRelated['events'][number]) {
  // In this device's time zone, whichever the event was made in.
  const at = parseISO(e.start)
  return whenLabel({ due: format(at, 'yyyy-MM-dd'), time: e.all_day ? null : format(at, 'HH:mm') })
}

function Group({ title, all, cards, children }: { title: string; all?: string; cards?: boolean; children: ReactNode[] }) {
  const beside = useBeside()
  const left = children.filter((c) => !(isValidElement<{ about?: string }>(c) && c.props.about && beside?.isGone(c.props.about)))
  if (!left.length) return null
  return (
    <section className="mt-5 animate-fade">
      <div className="mb-1 flex items-baseline justify-between">
        <h3 className="group-label">{title}</h3>
        {all && (
          <Link {...row()} to={all} className="tap relative text-xs font-medium text-accent hover:underline">
            See all
          </Link>
        )}
      </div>
      <ul className={cards ? 'mt-2 space-y-1.5' : 'divide-y divide-line/60'}>{left}</ul>
    </section>
  )
}

const ROW = '-mx-2 flex items-center gap-3 rounded-lg px-2 py-2.5 text-[0.9375rem] transition'
const CARD = 'press flex items-center gap-3 rounded-xl border border-line px-3 py-2.5 text-[0.9375rem] transition'

interface RowProps {
  /** What it is, as `unrelated.py` keeps it: `item:…`. Without it, it can't be taken away. */
  about?: string
  to: string
  icon: ReactNode
  text: ReactNode
  /** Its words, when `text` has links of its own among them. */
  named?: string
  under?: string
  note: string
  /** Drawn as a thin card of its own. */
  card?: boolean
}

function Row({ about, to, icon, text, named, under, note, card }: RowProps) {
  const beside = useBeside()
  if (beside?.choosing && about) return <TakeAway about={about} named={named ?? String(text)} under={under} card={card} />
  const look = clsx(card ? CARD : ROW, 'hover:bg-raised/60')
  const inside = (
    <>
      <span className="shrink-0 text-faint">{icon}</span>
      <span className="min-w-0 flex-1">
        <span className="block truncate">{typeof text === 'string' ? <DriveText text={text} /> : text}</span>
        {under && <span className="block truncate text-xs text-muted">{under}</span>}
      </span>
      {note && <span className="shrink-0 text-xs text-faint tabular-nums">{note}</span>}
    </>
  )
  return (
    <li data-beside={beside && about ? '' : undefined}>
      {named ? (
        <div className={clsx('under-links', look)}>
          <OpenLink to={to} label={[named, note].filter(Boolean).join(', ')} className="absolute inset-0 rounded-lg" />
          {inside}
        </div>
      ) : (
        <OpenLink to={to} className={look}>
          {inside}
        </OpenLink>
      )}
    </li>
  )
}

/** A row while saying what doesn't belong: a tap anywhere on it takes it away. */
function TakeAway({ about, named, under, card }: Pick<RowProps, 'under' | 'card'> & { about: string; named: string }) {
  const beside = useBeside()!
  return (
    <li data-beside>
      <button
        onClick={() => beside.take(about)}
        aria-label={`Take away ${named}`}
        className={clsx(card ? [CARD, 'w-full'] : [ROW, 'w-[calc(100%+1rem)]'], 'text-left hover:bg-raised/60')}
      >
        <MinusCircle size={16} className="shrink-0 text-accent" />
        <span className="min-w-0 flex-1">
          <span className="block truncate">{named}</span>
          {under && <span className="block truncate text-xs text-muted">{under}</span>}
        </span>
      </button>
    </li>
  )
}

interface WhoProps {
  about: string
  named: string
  icon: LucideIcon
  name: ReactNode
  phones: string[]
  from?: ReactNode
}

function Who({ about, named, icon: Icon, name, phones, from }: WhoProps) {
  const beside = useBeside()
  if (beside?.choosing) return <TakeAway about={about} named={named} />
  return (
    <li data-beside={beside ? '' : undefined} className="flex items-center gap-3 py-2.5 text-[0.9375rem]">
      <Icon size={16} className="shrink-0 text-faint" />
      <span className="min-w-0 flex-1 break-words [&_a]:hover:underline">
        <span className="[&_a]:text-accent">{name}</span>
        {from && <span className="block text-xs text-muted">{from}</span>}
      </span>
      <span className="flex shrink-0 flex-col items-end gap-1">
        {phones.map((n) => (
          <a
            key={n}
            {...row()}
            href={phoneHref(n)}
            className="tap relative flex items-center gap-1.5 text-accent tabular-nums hover:underline"
          >
            <Phone size={14} aria-hidden /> {n}
          </a>
        ))}
      </span>
    </li>
  )
}

/** A page in Harbour, or an address outside it, such as an email's, that Harbour may show itself. */
function OpenLink({ to, label, className, children }: { to: string; label?: string; className?: string; children?: ReactNode }) {
  return to.startsWith('/') ? (
    <Link {...row()} to={to} aria-label={label} className={className}>
      {children}
    </Link>
  ) : (
    <a {...row()} href={to} target="_blank" rel="noopener noreferrer" aria-label={label} className={className}>
      {children}
    </a>
  )
}
