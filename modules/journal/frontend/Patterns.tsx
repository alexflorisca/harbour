import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { format, parseISO } from 'date-fns'
import { ChevronRight, Waypoints } from 'lucide-react'
import { useState } from 'react'
import { ApiError } from '@/api'
import Card from '@/components/Card'
import Collapse from '@/components/Collapse'
import { EmptyState } from '@/components/EmptyState'
import Loading from '@/components/Loading'
import { PlaceholderRows } from '@/components/Placeholder'
import { plural } from '@/lib/format'
import { showError } from '@/lib/showError'
import { api, PATTERNS, type Pattern, type Patterns } from './api'
import { dayName, timeline } from './days'
import { ChooseAi } from '@/components/ChooseAi'

/** What keeps coming up in the journal. Looked for only when asked, as it means an AI reading the entries. */
export function PatternsView({ today }: { today: string }) {
  const qc = useQueryClient()
  const query = useQuery({
    queryKey: PATTERNS,
    queryFn: api.patterns,
    // A look carries on if the app is closed meanwhile, so one may be under way that this page didn't start.
    refetchInterval: (q) => (q.state.data?.looking ? 3000 : false),
  })
  const look = useMutation({
    mutationFn: api.look,
    onSuccess: (found) => qc.setQueryData(PATTERNS, found),
    onError: (e) => {
      // With the connection lost, the server is still looking; asking again finds out.
      if (!(e instanceof ApiError && (e.status === 0 || e.status === 409))) showError(e)
      void qc.invalidateQueries({ queryKey: PATTERNS })
    },
  })
  const p = query.data
  if (!p) return <Loading query={query} what="your patterns" />

  if (look.isPending || p.looking)
    return (
      <div role="status">
        <p className="px-1 text-sm text-muted">{p.reader ?? 'The AI'} is reading your entries. This can take a minute.</p>
        <PlaceholderRows />
      </div>
    )
  if (p.total < p.fewest)
    return (
      <EmptyState icon={<Waypoints size={22} />} title="Patterns need a little more to go on">
        You can look for them once you have {p.fewest} entries. You have {p.total}.
      </EmptyState>
    )
  if (!p.reader && !p.looked_at)
    return (
      <EmptyState icon={<Waypoints size={22} />} title="Finding patterns needs an AI" action={<ChooseAi />}>
        Claude, ChatGPT, Gemini or another, or a model on this computer.
      </EmptyState>
    )

  if (!p.looked_at)
    return (
      <EmptyState icon={<Waypoints size={22} />} title="See what keeps coming up" action={<LookButton onClick={() => look.mutate()} />}>
        {whoReads(p)}
      </EmptyState>
    )

  return (
    <>
      {p.hard && (
        <p className="mb-3 animate-enter rounded-xl bg-accent-soft px-4 py-3 text-sm text-ink">
          Some of what you wrote sounds very hard. You don’t have to carry it alone: talk to someone you trust, or{' '}
          <a
            href="https://findahelpline.com"
            target="_blank"
            rel="noreferrer"
            className="font-medium text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
          >
            find a free helpline
          </a>
          .
        </p>
      )}
      {p.patterns.length ? (
        <div className="space-y-3">
          {p.patterns.map((x) => (
            <PatternCard key={x.title} pattern={x} since={p.since!} today={today} />
          ))}
        </div>
      ) : (
        <EmptyState icon={<Waypoints size={22} />} title="Nothing recurring yet">
          Nothing came up often enough to call a pattern.
        </EmptyState>
      )}
      <div className="mt-6 flex flex-col items-center gap-3 text-center text-xs text-muted">
        <p className="max-w-xs">
          From {plural(p.read, 'entry', 'entries')} since {format(parseISO(p.since!), 'd MMMM yyyy')}.
          {p.new > 0 && ` ${plural(p.new, 'entry', 'entries')} added since.`} {p.reader && whoReads(p)}
        </p>
        {p.reader && <LookButton again onClick={() => look.mutate()} />}
      </div>
    </>
  )
}

const whoReads = (p: Patterns) =>
  p.stays_here
    ? 'The AI runs on the same computer as Harbour, so your entries stay there.'
    : `This sends your entries to ${p.reader}, and only when you tap the button. Entries that look like they hold passwords, bank details or identity numbers are left out.`

function LookButton({ again, onClick }: { again?: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className={clsx('press rounded-full px-4 py-2 text-sm font-medium', again ? 'bg-raised text-ink' : 'btn-accent bg-accent text-white')}
    >
      {again ? 'Look again' : 'Look for patterns'}
    </button>
  )
}

/** A pattern, when it showed up, and the entries behind it to check it against. */
function PatternCard({ pattern: p, since, today }: { pattern: Pattern; since: string; today: string }) {
  const [open, setOpen] = useState(false)
  const steps = timeline(
    p.entries.map((e) => e.day),
    since,
    today,
  )
  return (
    <Card title={p.title}>
      <p className="text-[0.9375rem] leading-relaxed text-pretty">{p.detail}</p>
      <button
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="tap relative mt-3 flex w-full items-center gap-1 text-left text-xs text-muted hover:text-ink"
      >
        <ChevronRight size={13} className={clsx('shrink-0 transition-transform duration-300 ease-spring', open && 'rotate-90')} />
        <span className="shrink-0">{plural(p.entries.length, 'entry', 'entries')}</span>
        {steps.length > 2 && (
          <span className="ml-auto flex min-w-0 justify-end gap-1 overflow-hidden pl-3" aria-hidden>
            {steps.map((on, i) => (
              <span key={i} className={clsx('size-1.5 shrink-0 rounded-full', on ? 'bg-accent' : 'bg-line')} />
            ))}
          </span>
        )}
      </button>
      <Collapse open={open}>
        <ul className="divide-y divide-line/60 pt-1">
          {p.entries.map((e) => (
            <li key={e.id} className="py-2.5">
              <p className="text-xs text-muted">{dayName(e.day, today)}</p>
              <p className="mt-0.5 line-clamp-4 text-sm break-words whitespace-pre-wrap">{e.text}</p>
            </li>
          ))}
        </ul>
      </Collapse>
    </Card>
  )
}
