import { useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { ChevronRight, UserRound } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import type { AskPerson, AskSource } from '../../api'
import Avatar from '../../components/Avatar'
import Collapse from '../../components/Collapse'
import { DriveText } from '../../components/DriveText'
import { itemIcon, plural, smartDate } from '../../lib/format'
import { openInside, openLink } from '../../lib/openLink'
import { contactPage, nameOf, personKey, phonesOf, roleOf } from '../../lib/people'
import { openRecord, recordDate, recordIcon, recordLabel } from '../../lib/records'
import type { Turn } from './useConversation'

/** Opens what an answer found: over the answer, which stays where it was. */
export function useOpenFound() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  return {
    openSource: (s: AskSource) => {
      if (s.source === 'record') openRecord(s.link, navigate)
      // An email opens as its text when the Email module is off.
      else if (!s.link || !openInside(s.link)) openInside(`/?item=${s.id}`)
    },
    openPerson: (p: AskPerson) => {
      qc.setQueryData(personKey(p.id), p)
      openLink(contactPage(p.id))
    },
  }
}

/** How many rows show before "Show more". */
const FIRST = 3

/** Under an answer: the people it says how to reach, then what it was taken from. When it cites nothing, what was
 * looked at waits behind one line. */
export function Found({ turn }: { turn: Turn }) {
  const { openSource, openPerson } = useOpenFound()
  const [open, setOpen] = useState(false)
  const people = turn.people.filter((p) => p.reach)
  const used = turn.sources.filter((s) => turn.cited.includes(s.n) && !people.some((p) => p.n === s.n))
  const row = (s: AskSource) => <SourceRow key={`${s.source}:${s.id}`} source={s} onOpen={() => openSource(s)} />
  const rows = [...people.map((p) => <PersonRow key={p.id} person={p} onOpen={() => openPerson(p)} />), ...used.map(row)]
  const lookedAt = rows.length ? [] : turn.sources.map(row)
  // A line that only hides one more row saves nothing.
  const first = rows.length <= FIRST + 1 ? rows : rows.slice(0, FIRST)
  const rest = lookedAt.length ? lookedAt : rows.slice(first.length)
  if (!first.length && !rest.length) return null

  const toggle = rest.length > 0 && (
    <button
      onClick={() => setOpen(!open)}
      aria-expanded={open}
      className={clsx('tap flex items-center gap-1 text-xs text-muted hover:text-ink', first.length ? 'w-full px-3.5 py-2.5' : 'py-1')}
    >
      {first.length ? (open ? 'Show fewer' : `${rest.length} more`) : `Looked at ${plural(rest.length, 'item')}`}
      <ChevronRight
        size={13}
        className={clsx('transition-transform duration-300 ease-spring', open && (first.length ? '-rotate-90' : 'rotate-90'))}
      />
    </button>
  )
  const card = 'overflow-hidden rounded-2xl border border-line bg-bg'
  if (!first.length)
    return (
      <div>
        {toggle}
        <Collapse open={open}>
          <ul className={clsx(card, 'mt-1 divide-y divide-line/60')}>{rest}</ul>
        </Collapse>
      </div>
    )
  return (
    <div className={clsx(card, 'animate-enter')}>
      <ul aria-label="Found in" className="divide-y divide-line/60">
        {first}
      </ul>
      {rest.length > 0 && (
        <Collapse open={open}>
          <ul className="divide-y divide-line/60 border-t border-line/60">{rest}</ul>
        </Collapse>
      )}
      {toggle && <div className="border-t border-line/60">{toggle}</div>}
    </div>
  )
}

function PersonRow({ person: p, onOpen }: { person: AskPerson; onOpen: () => void }) {
  const name = nameOf(p)
  const detail = [roleOf(p), ...p.emails.slice(0, 1).filter((e) => e !== name), ...phonesOf(p).slice(0, 1)].filter(Boolean)
  return (
    <Row
      icon={p.photo ? <Avatar photo={p.photo} className="size-6" /> : <UserRound size={16} />}
      title={name}
      detail={detail.slice(0, 2).join(' · ') || 'Contact'}
      n={p.n}
      onOpen={onOpen}
    />
  )
}

/** Who wrote an email, without their address. */
const sender = (from: string) => from.replace(/\s*<[^>]*>\s*$/, '').replace(/^"(.*)"$/, '$1') || from.replace(/[<>]/g, '')

function SourceRow({ source: s, onOpen }: { source: AskSource; onOpen: () => void }) {
  const record = s.source === 'record'
  const Icon = record ? recordIcon(s.kind) : itemIcon(s)
  const what = record ? recordLabel(s.kind) : s.from ? sender(s.from) : s.notebook
  const when = s.created_at && (record ? recordDate(s.created_at) : smartDate(s.created_at))
  return (
    <Row
      icon={<Icon size={16} />}
      title={<DriveText text={s.title} />}
      detail={[what, when].filter(Boolean).join(' · ')}
      n={s.n}
      onOpen={onOpen}
    />
  )
}

function Row({ icon, title, detail, n, onOpen }: { icon: ReactNode; title: ReactNode; detail: string; n?: number; onOpen: () => void }) {
  return (
    <li>
      <button onClick={onOpen} className="flex w-full items-center gap-3 px-3.5 py-2.5 text-left transition hover:bg-raised/60">
        <span className="grid size-6 shrink-0 place-items-center text-faint">{icon}</span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{title}</span>
          {detail && <span className="block truncate text-xs text-muted">{detail}</span>}
        </span>
        {n && (
          <span
            aria-label={`Source ${n}`}
            className="grid size-[18px] shrink-0 place-items-center rounded-full bg-accent-soft text-[0.625rem] font-semibold text-accent"
          >
            {n}
          </span>
        )}
        <ChevronRight size={15} className="shrink-0 text-faint" />
      </button>
    </li>
  )
}
