import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Hourglass } from 'lucide-react'
import { useState } from 'react'
import BackLink from '@/components/BackLink'
import Card from '@/components/Card'
import { EmptyState } from '@/components/EmptyState'
import Loading from '@/components/Loading'
import PageHeader from '@/components/PageHeader'
import { neighbour, row } from '@/lib/rows'
import { plural, smartDate } from '@/lib/format'
import { useScrolledHairline } from '@/lib/scrolled'
import { showError } from '@/lib/showError'
import { api, type Pick, type Picks } from './api'
import Reader from './Reader'

const KEY = ['mail', 'waiting', 'picks']

/** What the AI thinks of each unanswered email, to check before Contacts names anyone, and after. */
export default function WaitingPage() {
  const qc = useQueryClient()
  const { hairline, onScroll } = useScrolledHairline()
  const [open, setOpen] = useState<string | null>(null)
  // It reads in the background, so the list grows while there's something left.
  const picks = useQuery({ queryKey: KEY, queryFn: api.picks, refetchInterval: (q) => (q.state.data?.reading ? 4000 : false) })
  const p = picks.data
  const inbox = useQuery({ queryKey: ['mail'], queryFn: api.inbox })

  const change = (to: (was: Picks) => Picks) => qc.setQueryData<Picks>(KEY, (was) => was && to(was))
  const settled = () => qc.invalidateQueries({ queryKey: ['mail', 'waiting'] })
  const say = useMutation({
    mutationFn: ({ id, waiting }: { id: string; waiting: boolean }) => api.sayWaiting(id, waiting, true),
    onMutate: ({ id, waiting }) =>
      change((was) => ({ ...was, picks: was.picks.map((x) => (x.id === id ? { ...x, waiting, checked: true } : x)) })),
    onError: showError,
    onSettled: settled,
  })
  const show = useMutation({
    mutationFn: api.showWaiting,
    onMutate: (shown) => change((was) => ({ ...was, shown })),
    onError: showError,
    onSettled: settled,
  })

  const list = (title: string, rows: Pick[]) =>
    rows.length > 0 && (
      <Card title={title}>
        <ul className="divide-y divide-line/60">
          {rows.map((x) => (
            <Row key={x.id} x={x} onOpen={() => setOpen(x.id)} onSay={(waiting) => say.mutate({ id: x.id, waiting })} />
          ))}
        </ul>
      </Card>
    )

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-bg">
      <PageHeader title="Who’s waiting" icon={Hourglass} ground="bg" hairline={hairline} />
      <div className="min-h-0 flex-1 overflow-y-auto" onScroll={onScroll}>
        <div className="mx-auto w-full max-w-2xl space-y-3 px-4 pt-2 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pt-6 md:pb-8">
          <BackLink to="/email">Email</BackLink>
          <Loading query={picks} what="who’s waiting" />
          {p && (
            <>
              <p className="text-sm text-muted">
                {p.ai
                  ? `${p.ai} reads the emails sent to you in the last two weeks that you haven’t answered. Put right any it got wrong, and it learns from them.`
                  : 'This needs an AI, which you can choose in Settings. Until then only emails kept for Reply later count.'}
                {p.reading > 0 && ` ${plural(p.reading, 'email')} still to read.`}
                {p.private > 0 && ` ${plural(p.private, 'email')} kept from it, as private.`}
              </p>
              {(p.shown || p.picks.length > 0) && (
                <div className="flex flex-wrap items-center gap-3">
                  <button
                    onClick={() => show.mutate(!p.shown)}
                    className={p.shown ? 'btn-soft' : 'btn-primary'}
                  >
                    {p.shown ? 'Stop showing on Contacts' : 'Show on Contacts'}
                  </button>
                  <span className="text-sm text-muted">
                    {p.shown ? 'Shown at the top of Contacts.' : 'Contacts doesn’t mention this yet.'}
                  </span>
                </div>
              )}
              {list('Waiting for you', p.picks.filter((x) => x.waiting))}
              {list('No reply needed', p.picks.filter((x) => !x.waiting))}
              {!p.picks.length && !p.reading && (
                <EmptyState icon={<Hourglass size={20} />} title="Nobody is waiting">
                  {p.ai ? 'Unanswered emails sent to you show here once they’ve been read.' : 'Emails you keep for Reply later show here.'}
                </EmptyState>
              )}
            </>
          )}
        </div>
      </div>
      {open && <Reader key={open} id={open} thread={null} canAct={!!inbox.data?.can_act} onStep={(by) => setOpen((id) => (id && neighbour(id, by)) || id)} onClose={() => setOpen(null)} />}
    </main>
  )
}

function Row({ x, onOpen, onSay }: { x: Pick; onOpen: () => void; onSay: (waiting: boolean) => void }) {
  return (
    <li className="py-3">
      <button {...row({}, x.id)} onClick={onOpen} className="block w-full text-left">
        <span className="flex items-baseline gap-2">
          <span className="min-w-0 flex-1 truncate text-[0.9375rem] font-medium text-ink">{x.sender}</span>
          <span className="shrink-0 text-xs text-faint">{smartDate(x.at)}</span>
        </span>
        <span className="block truncate text-sm text-ink/80">{x.subject}</span>
        <span className="block text-sm text-muted">
          {[x.later && 'Kept for Reply later', x.about, x.said === 'unsure' && 'Not sure', x.new && 'First time writing'].filter(Boolean).join(' · ')}
        </span>
      </button>
      <div className="mt-2 flex items-center gap-1.5">
        {x.checked ? (
          <span className="inline-flex items-center gap-1.5 text-sm text-muted">
            <Check size={14} className="text-accent" /> Checked
          </span>
        ) : (
          <Choice onClick={() => onSay(x.waiting)}>Right</Choice>
        )}
        <Choice onClick={() => onSay(!x.waiting)}>{x.waiting ? 'No reply needed' : 'Needs a reply'}</Choice>
      </div>
    </li>
  )
}

function Choice({ onClick, children }: { onClick: () => void; children: string }) {
  return (
    <button onClick={onClick} className="btn-soft">
      {children}
    </button>
  )
}
