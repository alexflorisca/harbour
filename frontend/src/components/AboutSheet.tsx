import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell, CheckCircle2, EyeOff, Mail, Phone } from 'lucide-react'
import type { ReactNode } from 'react'
import { toast } from 'sonner'
import { api, ApiError, type ListItem, type PersonContact } from '../api'
import { ago, itemIcon, plural, smartDate } from '../lib/format'
import { openInside } from '../lib/openLink'
import { phoneHref } from '../lib/phones'
import { showError } from '../lib/showError'
import { whenLabel } from '../lib/tasks'
import CopyButton from './CopyButton'
import { DriveText } from './DriveText'
import EntityChip, { entityLabel, entityName } from './EntityChip'
import { ToolButton } from './item/parts'
import Loading from './Loading'
import PageSheet from './PageSheet'

/** Everything about one person, place or thing, gathered automatically, for its page and for opening over another.
 * `onHidden` is called once it's said not to be useful. */
export function useAbout(id: string, onHidden: () => void) {
  const qc = useQueryClient()
  const page = useQuery({ queryKey: ['entity', id], queryFn: () => api.entity(id) })
  const hide = useMutation({
    mutationFn: (hidden: boolean) => api.hideEntity(id, hidden),
    onSuccess: (_, hidden) => {
      qc.invalidateQueries({ queryKey: ['entity'] })
      qc.invalidateQueries({ queryKey: ['item'] })
      if (hidden) {
        toast.success(`${page.data ? entityName(page.data) : ''} won’t be shown as a connection`, {
          action: { label: 'Undo', onClick: () => hide.mutate(false) },
        })
        onHidden()
      }
    },
    onError: showError,
  })
  const e = page.data
  const gone = page.error instanceof ApiError && page.error.status === 404
  const body = (
    <div className="space-y-8">
      {!gone && <Loading query={page} what="this page" />}
      {gone && <p className="text-center text-sm text-muted">This page no longer exists.</p>}
      {e && (
        <>
          {e.contact && <ContactCard contact={e.contact} />}
          {(e.tasks.length > 0 || e.dates.length > 0) && (
            <Section title="Coming up">
              <ul className="space-y-1">
                {e.dates.map((d) => (
                  <Row
                    key={d.id}
                    icon={<Bell size={14} />}
                    text={d.text}
                    meta={smartDate(d.due)}
                    onClick={() => openInside(`/?item=${d.item_id}`, true)}
                  />
                ))}
                {e.tasks.map((t) => (
                  <Row
                    key={t.id}
                    icon={<CheckCircle2 size={14} />}
                    text={t.text}
                    meta={whenLabel(t) || (t.list ?? '')}
                    onClick={() => openInside(`/tasks?task=${t.id}`)}
                  />
                ))}
              </ul>
            </Section>
          )}
          {e.together.length > 0 && (
            <Section title="Often with">
              <div className="flex flex-wrap gap-1.5">
                {e.together.map((t) => (
                  <EntityChip key={t.id} entity={t} />
                ))}
              </div>
            </Section>
          )}
          <Section title="Notes about it">
            <Items items={e.items} />
          </Section>
          {e.emails.length > 0 && (
            <Section title="Emails">
              <Items items={e.emails} />
            </Section>
          )}
          {e.mentions.length > 0 && (
            <Section title="Also mentioned in">
              <Items items={e.mentions} />
            </Section>
          )}
        </>
      )}
    </div>
  )
  return {
    about: e,
    detail: e && `${entityLabel[e.kind]} · in ${plural(e.items.length, 'item')}`,
    body,
    hide: () => hide.mutate(!e?.hidden),
  }
}

/** A person, place or thing over whatever named it. */
export function OpenAbout({ id, onClose }: { id: string; onClose: () => void }) {
  const { about: e, detail, body, hide } = useAbout(id, onClose)
  return (
    <PageSheet
      title={e ? entityName(e) : 'About'}
      detail={detail}
      to={`/about/${id}`}
      actions={
        e && (
          <ToolButton
            icon={<EyeOff size={15} />}
            label={e.hidden ? 'Show this as a connection again' : 'Stop showing this as a connection'}
            onClick={hide}
          />
        )
      }
      onClose={onClose}
    >
      {body}
    </PageSheet>
  )
}

function ContactCard({ contact: c }: { contact: PersonContact }) {
  const role = [c.title, c.org].filter(Boolean).join(', ')
  const phones = c.phones?.split(', ').filter(Boolean) ?? []
  const mail = [c.sent && `${c.sent} sent`, c.received && `${c.received} received`, c.last_at && `last ${ago(c.last_at)}`]
    .filter(Boolean)
    .join(' · ')
  return (
    <div className="flex gap-3 rounded-xl border border-line p-3 text-sm">
      {c.photo && <img src={c.photo} alt="" referrerPolicy="no-referrer" className="size-12 shrink-0 rounded-full object-cover" />}
      <div className="min-w-0 space-y-1">
        {role && <p className="font-medium">{role}</p>}
        {c.emails.map((v) => (
          <span key={v} className="flex items-center gap-1">
            <a href={`mailto:${v}`} className="flex min-w-0 items-center gap-1.5 text-muted hover:text-ink">
              <Mail size={13} className="shrink-0" /> <span className="truncate">{v}</span>
            </a>
            <CopyButton text={v} className="p-1" />
          </span>
        ))}
        {phones.map((v) => (
          <span key={v} className="flex items-center gap-1">
            <a href={phoneHref(v)} className="flex items-center gap-1.5 text-accent hover:underline">
              <Phone size={13} className="shrink-0" /> {v}
            </a>
            <CopyButton text={v} className="p-1" />
          </span>
        ))}
        {mail && <p className="text-xs text-faint">{mail}</p>}
      </div>
    </div>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="mb-2 group-label">{title}</h2>
      {children}
    </section>
  )
}

function Row({ icon, text, meta, onClick }: { icon: ReactNode; text: string; meta: string; onClick: () => void }) {
  return (
    <li>
      <button onClick={onClick} className="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-raised/60">
        <span className="text-faint">{icon}</span>
        <span className="min-w-0 flex-1 truncate">
          <DriveText text={text} />
        </span>
        {meta && <span className="shrink-0 text-xs text-muted">{meta}</span>}
      </button>
    </li>
  )
}

function Items({ items }: { items: ListItem[] }) {
  return (
    <ul className="divide-y divide-line rounded-xl border border-line">
      {items.map((i) => {
        const Icon = itemIcon(i)
        return (
          <li key={i.id}>
            <button
              onClick={() => openInside(`/?item=${i.id}`, true)}
              className="flex w-full items-start gap-3 px-3 py-2.5 text-left hover:bg-bg"
            >
              <Icon size={14} className="mt-0.5 shrink-0 text-faint" />
              <span className="min-w-0 flex-1">
                <span className="flex items-baseline gap-2">
                  <span className="truncate text-sm font-medium">{i.title || 'Untitled'}</span>
                  <span className="ml-auto shrink-0 text-xs text-faint">{smartDate(i.created_at)}</span>
                </span>
                <span className="line-clamp-2 text-xs text-muted">
                  <DriveText text={i.summary || i.preview} />
                </span>
              </span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}
