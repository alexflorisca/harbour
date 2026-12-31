import { Cake, Mail, Pencil, Phone, type LucideIcon } from 'lucide-react'
import { useState } from 'react'
import type { Contact } from '../api'
import { ago } from '../lib/format'
import { birthdayWords, isOwn, nameOf, phonesOf, roleOf, usePerson, usePersonMail, usePersonRelated } from '../lib/people'
import { phoneHref } from '../lib/phones'
import Avatar from './Avatar'
import { Beside } from './Beside'
import CopyButton from './CopyButton'
import { ToolButton } from './item/parts'
import Loading from './Loading'
import { PersonForm } from './PersonForm'
import { RelatedEvents, RelatedNotes, RelatedTasks } from './Related'
import SheetHeader from './SheetHeader'
import Sheet from './Sheet'
import { row } from '../lib/rows'

/** Someone, over whatever page they were tapped on: how to reach them, what's on with them, then all their email. */
export function OpenContact({ id, onClose }: { id: string; onClose: () => void }) {
  const person = usePerson(id)
  const [editing, setEditing] = useState(false)
  const c = person.data
  if (c && editing) return <PersonForm person={c} onClose={() => setEditing(false)} onSaved={() => setEditing(false)} onDeleted={onClose} />
  return (
    <Sheet label={c ? nameOf(c) : 'Contact'} onClose={onClose} size="lg">
      {c ? (
        <Details contact={c} onEdit={isOwn(c) ? () => setEditing(true) : undefined} onClose={onClose} />
      ) : (
        <>
          <SheetHeader title={person.isError ? 'Can’t open this contact' : person.isLoading ? 'Opening…' : 'Contact'} onClose={onClose} />
          {person.isError ? (
            <p className="mt-1 text-sm text-muted">{(person.error as Error).message}</p>
          ) : (
            <Loading query={person} what="this contact" rows={2} lines={1} />
          )}
        </>
      )}
    </Sheet>
  )
}

function Details({ contact: c, onEdit, onClose }: { contact: Contact; onEdit?: () => void; onClose: () => void }) {
  const PersonMail = usePersonMail()
  const related = usePersonRelated(c.id)
  const name = nameOf(c)
  const role = roleOf(c)
  return (
    <>
      <SheetHeader
        before={c.photo && <Avatar photo={c.photo} className="size-12" />}
        title={name}
        detail={
          (role || (c.last_at && !PersonMail)) && (
            <>
              {role && <p>{role}</p>}
              {c.last_at && !PersonMail && <p className="text-xs">Last email {ago(c.last_at)}</p>}
            </>
          )
        }
        actions={onEdit && <ToolButton icon={<Pencil size={15} />} label="Edit" onClick={onEdit} />}
        onClose={onClose}
      />
      <div className="-mx-5 mt-3 min-h-0 flex-1 overflow-y-auto overscroll-contain px-5">
        <ul className="divide-y divide-line/60">
          {phonesOf(c).map((v) => (
            <Reach key={v} icon={Phone} href={phoneHref(v)} label={`Call ${name}`} text={v} />
          ))}
          {c.emails.map((v) => (
            <Reach key={v} icon={Mail} href={`mailto:${v}`} label={`Write to ${name}`} text={v} />
          ))}
          {c.birthday && (
            <li className="flex items-center gap-3 py-3 text-[0.9375rem]">
              <Cake size={16} className="shrink-0 text-faint" />
              <span title="Birthday" className="min-w-0 flex-1">
                {birthdayWords(c.birthday)}
              </span>
              <CopyButton text={birthdayWords(c.birthday)} className="-my-1.5 p-2" />
            </li>
          )}
        </ul>
        {related && (
          <Beside about={`person:${c.id}`}>
            <RelatedEvents events={related.events} />
            <RelatedTasks tasks={related.tasks} />
            <RelatedNotes notes={related.notes} all={related.more_notes && c.page_id ? `/about/${c.page_id}` : undefined} />
          </Beside>
        )}
        {PersonMail && c.emails.length > 0 && <PersonMail name={name} emails={c.emails} />}
      </div>
    </>
  )
}

const ROW = '-ml-2 flex min-w-0 flex-1 items-center gap-3 rounded-lg px-2 py-3 text-[0.9375rem] transition hover:bg-raised/60'

function Reach({ icon: Icon, href, label, text }: { icon: LucideIcon; href: string; label: string; text: string }) {
  return (
    <li className="flex items-center gap-1">
      <a {...row()} href={href} title={label} className={ROW}>
        <Icon size={16} className="shrink-0 text-faint" />
        <span className="min-w-0 flex-1 break-words text-accent">{text}</span>
      </a>
      <CopyButton text={text} className="p-2" />
    </li>
  )
}
