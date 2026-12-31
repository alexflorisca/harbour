import { useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { format, parseISO } from 'date-fns'
import { ChevronRight, X } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import Collapse from '@/components/Collapse'
import { api, type Overview, type Upcoming } from './api'
import Learn from './Learn'
import { headline, money, symbol } from './format'
import { Section } from './shared'
import { Tide } from './Tide'
import { dayLabel, PACE } from './ui'
import { showError } from '@/lib/showError'

export function Month({ o }: { o: Overview }) {
  const c = o.currency
  const qc = useQueryClient()
  const refresh = () => qc.invalidateQueries({ queryKey: ['finance'] })
  const skip = async (u: Upcoming) => {
    try {
      await api.skip(u.id, u.day)
      refresh()
      toast(`${u.name} left out this time`, { action: { label: 'Undo', onClick: () => api.skip(u.id, u.day, false).then(refresh) } })
    } catch (e) {
      showError(e)
    }
  }
  const label = (key: string) => o.category_list.find((x) => x.key === key)?.label ?? key
  const total = Math.max(o.income, o.bills + o.set_aside + o.spent, 1)
  const parts = [
    { label: 'Bills', value: o.bills, className: 'bg-accent/45' },
    { label: 'Set aside', value: o.set_aside, className: 'bg-accent/25' },
    { label: 'Spent', value: o.spent, className: 'bg-accent' },
  ].filter((p) => p.value > 0)
  // How far through the month today is.
  const [from, to, today] = [o.start, o.end, o.today].map((d) => parseISO(d).getTime())
  const gone = (today - from) / Math.max(to - from, 1)
  const top = Math.max(...o.categories.map((x) => Math.max(x.spent, x.typical)), 1)

  return (
    <>
      <Section>
        <p className="text-xs font-medium text-muted">Left to spend until {format(parseISO(o.end), 'd MMMM')}</p>
        <p className={clsx('mt-1 text-[2.5rem] leading-none font-bold tracking-[-0.03em] tabular-nums', o.left < 0 && 'text-muted')}>
          {money(Math.max(o.left, 0), c)}
        </p>
        <p className="mt-2 text-sm text-muted tabular-nums">{headline(o.left, o.per_day, o.days_left, c)}</p>
        {o.pace && <p className="mt-0.5 text-sm text-muted">{PACE[o.pace]}</p>}
        {(o.basis === 'balance' || o.income > 0) && <Tide left={o.left / Math.max(o.left + o.spent, 1)} gone={gone} symbol={symbol(c)} />}
        {o.basis === 'balance' && (
          <AddsUp>
            <FromBalance o={o} />
          </AddsUp>
        )}
        {o.basis === 'income' && o.income > 0 && (
          <AddsUp>
            <div className="mt-2 flex h-2 overflow-hidden rounded-full bg-raised" aria-hidden>
              {parts.map((p) => (
                <span
                  key={p.label}
                  className={clsx('h-full transition-[width] duration-500 ease-sheet', p.className)}
                  style={{ width: `${(p.value / total) * 100}%` }}
                />
              ))}
            </div>
            <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
              <div>
                <dt className="inline">Income </dt>
                <dd className="inline font-medium text-ink tabular-nums">{money(o.income, c)}</dd>
              </div>
              {parts.map((p) => (
                <div key={p.label}>
                  <dt className="inline">{p.label} </dt>
                  <dd className="inline font-medium text-ink tabular-nums">{money(p.value, c)}</dd>
                </div>
              ))}
            </dl>
          </AddsUp>
        )}
        {o.basis === 'income' && o.income === 0 && (
          <p className="mt-3 text-xs text-muted">No pay seen yet this month. Set your income in Plan to see what’s left.</p>
        )}
      </Section>

      {o.unsure.length > 0 && <Learn unsure={o.unsure} categories={o.category_list} currency={c} />}

      {o.upcoming.length > 0 && (
        <Section title="Coming up">
          <ul className="divide-y divide-line/60">
            {o.upcoming.map((u) => (
              <li key={u.id + u.day} className="flex items-center gap-3 py-2 text-sm">
                <span className="w-24 shrink-0 text-xs text-muted">{u.late ? 'Not seen yet' : dayLabel(u.day)}</span>
                <span className="min-w-0 flex-1 truncate">
                  {u.name}
                  {u.was !== null && (
                    <span className="block text-xs text-muted tabular-nums">
                      {-u.amount > -u.was ? 'Up' : 'Down'} from {money(-u.was, c, true)}
                    </span>
                  )}
                </span>
                <span className="tabular-nums">{money(-u.amount, c, true)}</span>
                <button
                  onClick={() => skip(u)}
                  aria-label={`${u.name} isn’t happening this time`}
                  title="Not this time"
                  className="tap press -mr-1 grid size-7 shrink-0 place-items-center rounded-full text-faint hover:bg-raised hover:text-ink"
                >
                  <X size={14} />
                </button>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {o.categories.some((x) => x.spent > 0) && (
        <Section title="Where it’s going">
          <ul className="space-y-2.5 pt-1 pb-0.5">
            {[
              ...o.categories.filter((x) => x.spent > 0 && x.category !== 'other').slice(0, 7),
              ...o.categories.filter((x) => x.spent > 0 && x.category === 'other'),
            ].map((x) => (
              <li key={x.category}>
                <div className="flex items-baseline justify-between gap-2 text-sm">
                  <span>{label(x.category)}</span>
                  <span className="text-xs text-muted tabular-nums">
                    <span className="text-sm font-medium text-ink">{money(x.spent, c)}</span>
                    {x.typical > 0 && ` · usually ${money(x.typical, c)}`}
                  </span>
                </div>
                <div className="relative mt-1 h-1.5 rounded-full bg-raised">
                  <span
                    className="absolute inset-y-0 left-0 rounded-full bg-accent transition-[width] duration-500 ease-sheet"
                    style={{ width: `${(x.spent / top) * 100}%` }}
                  />
                  {x.typical > 0 && (
                    <span
                      className="absolute -inset-y-0.5 w-0.5 rounded-full bg-muted/60"
                      style={{ left: `${(x.typical / top) * 100}%` }}
                      title="Usual"
                    />
                  )}
                </div>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {o.accounts.length > 0 && (
        <Section title="Accounts">
          <ul className="divide-y divide-line/60">
            {o.accounts.map((a) => (
              <li key={a.id} className="flex items-center gap-3 py-2 text-sm">
                <span className="min-w-0 flex-1 truncate">
                  {a.name}
                  {a.bank && <span className="text-xs text-muted"> · {a.bank}</span>}
                </span>
                <span className="tabular-nums">{a.balance === null ? '—' : money(a.balance, a.currency, true)}</span>
              </li>
            ))}
          </ul>
          {o.accounts.length > 1 && (
            <p className="flex justify-between border-t border-line/60 pt-2 text-xs text-muted">
              <span>All together</span>
              <span className="font-medium text-ink tabular-nums">{money(o.net_worth, c)}</span>
            </p>
          )}
        </Section>
      )}
    </>
  )
}

/** Where the figure comes from, a tap away: the page leads with the one number. */
function AddsUp({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="tap relative flex items-center gap-1 text-xs text-muted transition hover:text-ink"
      >
        How it adds up
        <ChevronRight size={13} className={clsx('transition-transform duration-300 ease-spring', open && 'rotate-90')} />
      </button>
      <Collapse open={open}>{children}</Collapse>
    </>
  )
}

/** What's left from the everyday account's balance: what's in it, less the bills still to come and what goals still
 * need. Spaces are reserved, so they're shown apart and never counted. */
function FromBalance({ o }: { o: Overview }) {
  const c = o.currency
  const parts = [
    { label: 'Bills to come', value: o.bills_to_come, className: 'bg-accent/45' },
    { label: 'Still to set aside', value: o.still_to_set_aside, className: 'bg-accent/25' },
    { label: 'Left', value: Math.max(o.left, 0), className: 'bg-accent' },
  ].filter((p) => p.value > 0)
  const total = Math.max(o.in_hand, o.bills_to_come + o.still_to_set_aside, 1)
  const from = o.in_hand_from.length === 1 ? o.in_hand_from[0] : 'your accounts'
  return (
    <>
      <div className="mt-2 flex h-2 overflow-hidden rounded-full bg-raised" aria-hidden>
        {parts.map((p) => (
          <span
            key={p.label}
            className={clsx('h-full transition-[width] duration-500 ease-sheet', p.className)}
            style={{ width: `${(p.value / total) * 100}%` }}
          />
        ))}
      </div>
      <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        <div>
          <dt className="inline">In {from} </dt>
          <dd className="inline font-medium text-ink tabular-nums">{money(o.in_hand, c)}</dd>
        </div>
        {parts
          .filter((p) => p.label !== 'Left')
          .map((p) => (
            <div key={p.label}>
              <dt className="inline">{p.label} </dt>
              <dd className="inline font-medium text-ink tabular-nums">{money(p.value, c)}</dd>
            </div>
          ))}
      </dl>
      {o.reserved > 0 && (
        <p className="mt-1 text-xs text-muted tabular-nums">
          {money(o.reserved, c)} in Spaces and savings is reserved, so it isn’t counted.
        </p>
      )}
    </>
  )
}
