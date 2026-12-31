import { useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { Eye, EyeOff, Landmark, Plus, Wallet } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { Middle, OVER_BACKDROP, useBackdrop } from '@/components/Backdrop'
import { EmptyState } from '@/components/EmptyState'
import Loading from '@/components/Loading'
import Tabs from '@/components/Tabs'
import { useScrolledHairline } from '@/lib/scrolled'
import { useToday } from '@/lib/today'
import { newest } from '@/offline/newest'
import Accounts from './Accounts'
import { AddAccount } from './ManualAccounts'
import { api } from './api'
import Connect, { type Connecting } from './Connect'
import Plan from './Plan'
import { amountsHidden, hideAmountsClass, setAmountsHidden } from './ui'
import Transactions from './Transactions'
import PageHeader, { HeaderButton } from '@/components/PageHeader'
import { Month } from './Month'
import { TideBehind, tideOf } from './Tide'

type Tab = 'month' | 'transactions' | 'plan' | 'accounts'

const TABS: { key: Tab; label: string }[] = [
  { key: 'month', label: 'This month' },
  { key: 'transactions', label: 'Spending' },
  { key: 'plan', label: 'Plan' },
  { key: 'accounts', label: 'Accounts' },
]

/**
 * Money, worked out for you: bank accounts sync on their own, transactions sort themselves into categories, and
 * the month comes down to one number, what's left to spend, with the bills still to come and the goals behind it.
 */
export default function MoneyPage() {
  const { hairline, onScroll } = useScrolledHairline()
  const { ref, main, wide } = useBackdrop()
  const [params, setParams] = useSearchParams()
  const tab = (TABS.find((t) => t.key === params.get('tab'))?.key ?? 'month') as Tab
  // Follows the clock, so a page left open overnight shows the new day's month and pace.
  const today = useToday()
  const qc = useQueryClient()
  const overview = useQuery({
    queryKey: ['finance', today],
    queryFn: () => api.overview(today),
    // The first look of a new day shows the last one's while today's loads.
    placeholderData: () => newest(qc, (key) => key[0] === 'finance' && key.length === 2),
  })
  const [connecting, setConnecting] = useState<Connecting | null>(null)
  const [adding, setAdding] = useState(false)
  const [hidden, setHidden] = useState(amountsHidden)
  const toggleHidden = () => {
    setAmountsHidden(!hidden)
    setHidden(!hidden)
  }

  useEffect(() => {
    if (params.get('bank') !== 'connected') return
    toast.success('Bank connected')
    qc.invalidateQueries({ queryKey: ['finance'] })
    setParams((p) => (p.delete('bank'), p), { replace: true })
  }, [params, setParams, qc])

  const go = (key: Tab) => setParams((p) => (p.delete('q'), p.delete('payment'), key === 'month' ? p.delete('tab') : p.set('tab', key), p), { replace: true })
  const o = overview.data

  return (
    <main
      ref={ref}
      className={clsx('flex min-w-0 flex-1 flex-col', wide ? OVER_BACKDROP : 'bg-bg', hideAmountsClass)}
      data-hide-amounts={hidden || undefined}
    >
      {wide && <TideBehind main={main} level={o && tideOf(o)} />}
      <PageHeader
        clear={wide}
        title="Money"
        icon={Wallet}
        ground="bg"
        hairline={hairline}
        actions={
          o?.has_data && (
            <HeaderButton
              icon={hidden ? EyeOff : Eye}
              onClick={toggleHidden}
              aria-pressed={hidden}
              title={hidden ? 'Show amounts' : 'Hide amounts'}
            />
          )
        }
      />

      {wide && <Middle />}
      <div className={clsx('min-h-0 flex-1 overflow-y-auto', wide && 'on-middle relative')} onScroll={onScroll}>
        <div className="middle-page mx-auto w-full max-w-2xl px-4 pt-2 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pt-6 md:pb-8">
          <Loading query={overview} what="your accounts" />
          {o && !o.has_data && (
            <EmptyState
              scene="coins"
              title="Your money, in one calm place"
              action={
                <div className="flex flex-col items-center gap-2">
                  <button
                    onClick={() => setConnecting({ bank: null })}
                    className="btn-primary"
                  >
                    <Landmark size={15} /> Connect your bank
                  </button>
                  <button
                    onClick={() => setAdding(true)}
                    className="btn-text"
                  >
                    <Plus size={14} /> Add an account by hand
                  </button>
                </div>
              }
            >
              Connect your bank to bring in balances and transactions on their own. Harbour can only read them; it can’t move money. Any
              other bank works with statement files.
            </EmptyState>
          )}
          {o && !o.has_data && adding && <AddAccount onDone={() => setAdding(false)} />}

          {o?.has_data && (
            <>
              <Tabs tabs={TABS.map((t) => ({ ...t, go: () => go(t.key) }))} current={tab} label="Money" />
              <div key={tab} className="mt-4 animate-fade space-y-3">
                {tab === 'month' && <Month o={o} behind={wide} />}
                {tab === 'transactions' && (
                  <Transactions
                    key={params.get('q')}
                    categories={o.category_list}
                    find={params.get('q') ?? ''}
                    payment={params.get('payment') ?? ''}
                    hidden={hidden}
                  />
                )}
                {tab === 'plan' && <Plan o={o} />}
                {tab === 'accounts' && <Accounts o={o} onConnect={setConnecting} />}
              </div>
            </>
          )}
        </div>
      </div>
      {connecting && o && <Connect banks={o.banks} links={o.links} start={connecting} onClose={() => setConnecting(null)} />}
    </main>
  )
}
