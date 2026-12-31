import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Paperclip, Trash2 } from 'lucide-react'
import Section from '@/components/Card'
import { smartDate } from '@/lib/format'
import { api, type Draft } from './api'
import { discard, DRAFTS } from './sending'

/** New emails not sent yet, and any that couldn't be, to carry on with. */
export default function Drafts({ onOpen, writing }: { onOpen: (id: string) => void; writing: string | null }) {
  const qc = useQueryClient()
  const drafts = useQuery({ queryKey: DRAFTS, queryFn: api.drafts })
  const list = drafts.data?.drafts.filter((d) => d.id !== writing) ?? []
  if (!list.length) return null
  return (
    <Section title="Drafts">
      <ul className="-mx-2 divide-y divide-line/60">
        {list.map((d) => (
          <li key={d.id} className="group flex items-center gap-1 px-2">
            <button onClick={() => onOpen(d.id)} className="min-w-0 flex-1 py-2.5 text-left">
              <span className="flex items-baseline gap-2">
                <span className="min-w-0 flex-1 truncate text-[0.9375rem]">
                  {names(d) || <span className="text-muted">Nobody yet</span>}
                </span>
                {d.files.length > 0 && <Paperclip size={12} aria-label="Has attachments" className="shrink-0 self-center text-faint" />}
                <span className="shrink-0 text-xs text-faint">{smartDate(d.updated_at)}</span>
              </span>
              <span className="block truncate text-sm text-muted">
                {d.subject || '(no subject)'}
                {d.snippet && <span className="text-faint"> · {d.snippet}</span>}
              </span>
              {d.status === 'failed' && <span className="block text-xs text-danger">Not sent. {d.error}</span>}
            </button>
            <button
              onClick={() => discard(qc, d.id)}
              aria-label={`Discard the draft to ${names(d) || 'nobody yet'}`}
              title="Discard"
              className="press tap relative grid size-8 shrink-0 place-items-center rounded-full text-faint transition hover:bg-raised hover:text-ink on-hover"
            >
              <Trash2 size={15} />
            </button>
          </li>
        ))}
      </ul>
    </Section>
  )
}

const names = (d: Draft) => [...d.to, ...d.cc, ...d.bcc].map((p) => p.name || p.address).join(', ')
