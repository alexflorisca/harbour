import { Book, Cake, CalendarDays, Circle, Contact, Hash, Mail, Phone, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import type { ListItem } from '../../api'
import { ago, ItemGlyph, itemIcon, itemLabel, smartDate, Snippet } from '../../lib/format'
import { birthdayWords, nameOf, phonesOf, roleOf, usePerson, usePersonRelated } from '../../lib/people'
import { phoneHref } from '../../lib/phones'
import Avatar from '../Avatar'
import CopyButton from '../CopyButton'
import { DriveText } from '../DriveText'
import { eventWhen } from '../Related'

/** The highlighted result: a note or email, someone in Contacts, or anything else by what its row says. */
export type Previewed =
  { item: ListItem } | { person: string; name: string } | { icon: LucideIcon; label: string; title: string; detail?: string }

/** Beside the results on desktop: what the highlighted one is, before it's opened. Empty on a row that isn't a result. */
export function Preview({ of }: { of: Previewed | null }) {
  return (
    <aside
      aria-label="Preview"
      className="hidden max-h-[64vh] w-[360px] shrink-0 overflow-y-auto border-l border-line bg-bg/60 p-5 md:block"
    >
      {of && (
        <>
          {'item' in of ? (
            <ItemPreview item={of.item} />
          ) : 'person' in of ? (
            <PersonPreview key={of.person} id={of.person} name={of.name} />
          ) : (
            <RowPreview {...of} />
          )}
          <p className="mt-4 text-2xs text-faint">↵ to open</p>
        </>
      )}
    </aside>
  )
}

const TITLE = 'mt-1.5 text-base leading-snug font-semibold break-words'

function Kind({ icon: Icon, children }: { icon: LucideIcon; children: ReactNode }) {
  return (
    <div className="flex items-center gap-1.5 text-2xs text-faint">
      <Icon size={12} className="shrink-0" /> {children}
    </div>
  )
}

function RowPreview({ icon, label, title, detail }: { icon: LucideIcon; label: string; title: string; detail?: string }) {
  return (
    <>
      <Kind icon={icon}>{label}</Kind>
      <h3 className={TITLE}>
        <DriveText text={title} />
      </h3>
      {detail && <p className="mt-1 text-[0.8125rem] text-muted">{detail}</p>}
    </>
  )
}

/** How to reach someone, and the next few things with them. Their name shows until the rest has loaded. */
function PersonPreview({ id, name }: { id: string; name: string }) {
  const c = usePerson(id).data
  const related = usePersonRelated(id)
  const role = c && roleOf(c)
  return (
    <>
      <Kind icon={Contact}>Contact{c?.last_at && ` · Last email ${ago(c.last_at)}`}</Kind>
      <div className="mt-1.5 flex items-center gap-3">
        {c?.photo && <Avatar photo={c.photo} className="size-12" />}
        <div className="min-w-0">
          <h3 className="text-base leading-snug font-semibold break-words">{c ? nameOf(c) : name}</h3>
          {role && <p className="text-[0.8125rem] text-muted">{role}</p>}
        </div>
      </div>
      {c && (
        <ul className="mt-3 space-y-2 text-[0.8125rem]">
          {phonesOf(c).map((v) => (
            <Line key={v} icon={Phone} copy={v}>
              <a href={phoneHref(v)} tabIndex={-1} className="text-accent hover:underline">
                {v}
              </a>
            </Line>
          ))}
          {c.emails.map((v) => (
            <Line key={v} icon={Mail} copy={v}>
              {v}
            </Line>
          ))}
          {c.birthday && (
            <Line icon={Cake} copy={birthdayWords(c.birthday)}>
              {birthdayWords(c.birthday)}
            </Line>
          )}
        </ul>
      )}
      {related && (
        <>
          <Few title="Coming up">
            {related.events.slice(0, 3).map((e) => (
              <Line key={`${e.account_id}:${e.id}`} icon={CalendarDays} note={eventWhen(e)}>
                {e.title}
              </Line>
            ))}
          </Few>
          <Few title="To do">
            {related.tasks.slice(0, 3).map((t) => (
              <Line key={t.id} icon={Circle}>
                <DriveText text={t.text} />
              </Line>
            ))}
          </Few>
          <Few title="Notes">
            {related.notes.slice(0, 3).map((n) => (
              <li key={n.id} className="flex gap-2">
                <ItemGlyph item={n} size={14} className="mt-0.5 shrink-0 text-faint" />
                <span className="min-w-0 break-words">{n.title || 'Untitled'}</span>
              </li>
            ))}
          </Few>
        </>
      )}
    </>
  )
}

function Few({ title, children }: { title: string; children: ReactNode[] }) {
  if (!children.length) return null
  return (
    <section className="mt-4">
      <h4 className="group-label">{title}</h4>
      <ul className="mt-1.5 space-y-2 text-[0.8125rem]">{children}</ul>
    </section>
  )
}

function Line({ icon: Icon, note, copy, children }: { icon: LucideIcon; note?: string; copy?: string; children: ReactNode }) {
  return (
    <li className="flex gap-2">
      <Icon size={14} className="mt-0.5 shrink-0 text-faint" />
      <span className="min-w-0 break-words">
        {children}
        {note && <span className="block text-xs text-faint">{note}</span>}
      </span>
      {copy && <CopyButton text={copy} inSearch className="-my-px self-start p-1" />}
    </li>
  )
}

function ItemPreview({ item }: { item: ListItem }) {
  const Icon = itemIcon(item)
  return (
    <>
      <div className="flex items-center gap-1.5 text-2xs text-faint">
        <Icon size={12} /> {itemLabel(item)} · {smartDate(item.updated_at)}
      </div>
      <h3 className="mt-1.5 text-base leading-snug font-semibold">{item.title || 'Untitled'}</h3>
      {item.notebook_name && (
        <p className="mt-1 flex items-center gap-1 text-xs text-muted">
          <Book size={11} /> {item.notebook_name}
        </p>
      )}
      {item.tags.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1">
          {item.tags.map((t) => (
            <span key={t} className="flex items-center rounded bg-raised px-1.5 py-0.5 text-2xs text-muted">
              <Hash size={9} />
              {t}
            </span>
          ))}
        </div>
      )}
      {item.summary && (
        <p className="mt-3 text-[0.8125rem] leading-relaxed">
          <DriveText text={item.summary} />
        </p>
      )}
      {item.snippet ? (
        <p className="mt-3 rounded-lg border border-line bg-panel p-2.5 text-[0.8125rem] leading-relaxed text-muted">
          <Snippet text={item.snippet} />
        </p>
      ) : (
        item.preview && (
          <p className="mt-3 text-[0.8125rem] leading-relaxed whitespace-pre-line text-muted">
            <DriveText text={item.preview} />
          </p>
        )
      )}
    </>
  )
}
