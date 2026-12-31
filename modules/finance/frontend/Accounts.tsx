import { useQueryClient } from '@tanstack/react-query'
import { Landmark, Plus, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { type Overview } from './api'
import type { Connecting } from './Connect'
import { Section } from './shared'
import { BankCard } from './BankCard'
import { ManualRow, AddAccount } from './ManualAccounts'

/** Bank connections and the accounts they bring, plus accounts kept by hand with statements imported. */
export default function Accounts({ o, onConnect }: { o: Overview; onConnect: (c: Connecting) => void }) {
  const qc = useQueryClient()
  const refresh = () => qc.invalidateQueries({ queryKey: ['finance'] })
  const [adding, setAdding] = useState(false)
  const manual = o.accounts.filter((a) => !a.link_id)
  const connected = new Set(o.links.map((l) => l.provider))
  // Another bank to offer: one not connected yet, or open banking, which connects any number.
  const more = o.banks.some((b) => b.connect === 'aggregator' || !connected.has(b.key))

  return (
    <>
      {o.links.map((l) => (
        <BankCard
          key={l.id}
          link={l}
          bank={o.banks.find((b) => b.key === l.provider)}
          accounts={o.accounts.filter((a) => a.link_id === l.id)}
          onChange={refresh}
          onReconnect={(bank) => onConnect({ bank, link: l })}
        />
      ))}

      {manual.length > 0 && (
        <Section title="Kept by hand">
          <ul className="divide-y divide-line/60">
            {manual.map((a) => (
              <ManualRow key={a.id} account={a} onChange={refresh} />
            ))}
          </ul>
        </Section>
      )}

      {adding && <AddAccount onDone={() => (setAdding(false), refresh())} />}
      <div className="flex flex-wrap justify-center gap-2 pt-1">
        {more && (
          <button
            onClick={() => onConnect({ bank: null })}
            className={o.links.length ? 'btn-text' : 'btn-primary'}
          >
            <Landmark size={o.links.length ? 14 : 15} /> {o.links.length ? 'Connect another bank' : 'Connect your bank'}
          </button>
        )}
        <button
          onClick={() => setAdding(true)}
          className="btn-text"
        >
          <Plus size={14} /> Add an account by hand
        </button>
      </div>

      <p className="flex items-start gap-1.5 px-1 pt-2 text-xs text-muted">
        <ShieldCheck size={14} className="mt-px shrink-0" />
        Connections are read-only: Harbour can read balances and transactions but never move money. Starling and Monzo connect through
        their own APIs{o.bank_sync ? '; other banks through Enable Banking, a regulated open banking provider' : ''}. Any bank works with CSV
        or OFX statements.
      </p>
    </>
  )
}
