import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { ReceiptText, Search } from 'lucide-react'
import { useDeferredValue, useState } from 'react'
import { toast } from 'sonner'
import Choose from '@/components/Choose'
import { NoMatches } from '@/components/EmptyState'
import Loading from '@/components/Loading'
import { api, type Category, type Transaction } from './api'
import { money } from './format'
import { PaymentSheet } from './Payment'
import { CategorySheet, Section } from './shared'
import { dayLabel, tidy } from './ui'
import { showError } from '@/lib/showError'
import { row } from '@/lib/rows'

const PAGE = 100

/** Every transaction, newest first, grouped by day. Tapping a category changes it for that place from now on;
 * tapping the rest of a payment opens it, with its receipt. `find` is what to search them for at first, and
 * `payment` the one to open. */
export default function Transactions({
  categories,
  find = '',
  payment = '',
  hidden,
}: {
  categories: Category[]
  find?: string
  payment?: string
  hidden: boolean
}) {
  const qc = useQueryClient()
  const [q, setQ] = useState(find)
  const [category, setCategory] = useState('')
  const query = useDeferredValue(q.trim())
  const [picking, setPicking] = useState<Transaction | null>(null)
  const [opened, setOpened] = useState(payment)
  const list = useInfiniteQuery({
    queryKey: ['finance', 'transactions', query, category],
    queryFn: ({ pageParam }) => api.transactions({ q: query, category, before: pageParam, limit: PAGE }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1].day + last[last.length - 1].id : undefined),
  })
  const rows = list.data?.pages.flat() ?? []
  const listed = rows.find((t) => t.id === opened)
  // One that isn't in the list so far, come to from its receipt.
  const elsewhere = useQuery({
    queryKey: ['finance', 'transaction', opened],
    queryFn: () => api.transaction(opened),
    enabled: !!opened && !listed,
  })
  const open = listed ?? (opened ? elsewhere.data : undefined)
  const label = (key: string) => categories.find((c) => c.key === key)?.label ?? key

  const days: [string, Transaction[]][] = []
  for (const t of rows) {
    const last = days[days.length - 1]
    if (last && last[0] === t.day) last[1].push(t)
    else days.push([t.day, [t]])
  }

  const pick = async (t: Transaction, key: string) => {
    setPicking(null)
    if (key === t.category) return
    try {
      const got = await api.setCategory(t.id, key)
      qc.invalidateQueries({ queryKey: ['finance'] })
      toast(got.moved > 0 ? `${label(key)}, with ${got.moved} more from the same place` : `${label(key)} from now on`, {
        action: {
          label: 'Undo',
          onClick: () => api.undoCategory(got.was).then(() => qc.invalidateQueries({ queryKey: ['finance'] }), showError),
        },
      })
    } catch (e) {
      showError(e)
    }
  }

  return (
    <>
      <div className="flex gap-2">
        <label className="flex min-w-0 flex-1 items-center gap-2 rounded-xl bg-raised px-3 py-2 text-sm">
          <Search size={15} className="text-faint" />
          <input
            data-list-search
            value={q}
            onChange={(e) => setQ(e.target.value)}
            enterKeyHint="search"
            placeholder="Search transactions"
            className="min-w-0 flex-1 bg-transparent placeholder:text-faint focus:outline-none"
          />
        </label>
        <Choose
          label="Category"
          value={category}
          options={[{ value: '', label: 'All' }, ...categories.map((c) => ({ value: c.key as string, label: c.label }))]}
          onChange={setCategory}
          className="flex w-32 shrink-0 items-center gap-2 rounded-xl bg-raised px-3 py-2 text-left text-sm text-ink"
        />
      </div>

      <Loading query={list} what="your transactions" />
      {list.data &&
        !rows.length &&
        (query ? <NoMatches q={query} /> : <p className="py-10 text-center text-sm text-muted">No transactions here yet.</p>)}

      {!!days.length && (
        <Section>
          {days.map(([day, ts]) => (
            <section key={day} className="not-first:mt-4">
              <h2 className="group-label">{dayLabel(day)}</h2>
              <ul className="divide-y divide-line/60">
                {ts.map((t) => (
                  <li key={t.id} className="relative flex items-center gap-3 py-2">
                    <div className="min-w-0 flex-1">
                      {/* Its tap area is the whole row, with the category above it. */}
                      <button
                        {...row()}
                        onClick={() => setOpened(t.id)}
                        className="row-own block max-w-full truncate text-left text-sm focus-visible:after:bg-accent/10 focus-visible:after:ring-2 focus-visible:after:ring-accent/70 after:absolute after:inset-0 after:-mx-2 after:rounded-xl after:transition hover:after:bg-raised/50"
                      >
                        {tidy(t.payee || t.description)}
                      </button>
                      <button
                        onClick={() => setPicking(t)}
                        className="relative z-10 mt-0.5 rounded-full bg-raised px-2 py-0.5 text-2xs text-muted transition hover:bg-accent-soft hover:text-ink"
                      >
                        {label(t.category)}
                      </button>
                      {t.receipt && (
                        <ReceiptText size={13} role="img" aria-label="Has a receipt" className="ml-2 inline align-[-2px] text-muted" />
                      )}
                      {t.pending > 0 && <span className="ml-2 text-2xs text-muted">Pending</span>}
                    </div>
                    <span
                      className={clsx(
                        'shrink-0 text-sm tabular-nums',
                        t.amount > 0 && 'font-medium text-accent',
                        t.category === 'transfer' && 'text-muted',
                      )}
                    >
                      {t.amount > 0 ? '+' : ''}
                      {money(Math.abs(t.amount), t.currency, true)}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </Section>
      )}

      {list.hasNextPage && (
        <button {...row()} onClick={() => list.fetchNextPage()} disabled={list.isFetchingNextPage} className="btn-text mx-auto block">
          Show older
        </button>
      )}

      {open && <PaymentSheet payment={open} hidden={hidden} onClose={() => setOpened('')} />}
      {picking && (
        <CategorySheet
          categories={categories}
          current={picking.category}
          title={tidy(picking.payee || picking.description)}
          onPick={(key) => pick(picking, key)}
          onClose={() => setPicking(null)}
        />
      )}
    </>
  )
}
