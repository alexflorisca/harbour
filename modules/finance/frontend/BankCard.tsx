import { formatDistanceToNowStrict, parseISO } from 'date-fns'
import { RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { ask } from '@/lib/ask'
import { api, type Account, type BankOption, type Link } from './api'
import { BANKS } from './banks'
import { money } from './format'
import { QuietButton, Section } from './shared'
import { showError } from '@/lib/showError'
import { BankDetails } from './BankDetails'

export function BankCard({
  link: l,
  bank,
  accounts,
  onChange,
  onReconnect,
}: {
  link: Link
  bank: BankOption | undefined
  accounts: Account[]
  onChange: () => void
  onReconnect: (bank: BankOption) => void
}) {
  const [syncing, setSyncing] = useState(false)
  const guide = BANKS[l.provider]
  const expired = l.status === 'expired'
  const waiting = l.status === 'waiting'
  const sync = async () => {
    setSyncing(true)
    try {
      const got = await api.syncLink(l.id)
      toast(
        got.waiting
          ? `Still waiting for you to approve Harbour in ${guide?.approveIn ?? 'the bank’s app'}`
          : got.added
            ? `${got.added} new transactions`
            : 'Up to date',
      )
      onChange()
    } catch (e) {
      showError(e)
    } finally {
      setSyncing(false)
    }
  }
  const reconnect = async () => {
    if (bank && bank.connect !== 'aggregator') return onReconnect(bank)
    try {
      const { url } = await api.connect(l.aspsp, l.country, null, l.id)
      window.location.href = url
    } catch (e) {
      showError(e)
    }
  }
  const disconnect = async () => {
    const yes = await ask({
      title: `Disconnect ${l.aspsp}?`,
      body: guide?.disconnect ?? 'Harbour stops reading these accounts. What’s already here stays.',
      action: 'Disconnect',
      danger: true,
    })
    if (!yes) return
    try {
      await api.disconnect(l.id)
    } catch (e) {
      showError(e)
    }
    onChange()
  }
  const days = l.valid_until ? Math.ceil((parseISO(l.valid_until).getTime() - Date.now()) / 86_400_000) : null

  return (
    <Section
      title={l.aspsp}
      action={
        !expired && (
          <button
            onClick={sync}
            disabled={syncing}
            aria-label="Sync now"
            className="tap press grid size-7 place-items-center rounded-full text-muted hover:bg-raised hover:text-ink disabled:opacity-50"
          >
            <RefreshCw size={14} className={syncing ? 'animate-spin' : ''} />
          </button>
        )
      }
    >
      <ul className="divide-y divide-line/60">
        {accounts.map((a) => (
          <li key={a.id} className="py-2 text-sm">
            <div className="flex items-center gap-3">
              <span className="min-w-0 flex-1 truncate">
                {a.name}
                {a.iban_tail && <span className="text-xs text-muted"> ··{a.iban_tail}</span>}
              </span>
              <span className="tabular-nums">{a.balance === null ? '—' : money(a.balance, a.currency, true)}</span>
            </div>
            {!a.is_space && <BankDetails account={a} onChange={onChange} />}
          </li>
        ))}
      </ul>
      {l.no_identifiers && guide?.noIdentifiers && <p className="mt-1 text-xs text-muted">{guide.noIdentifiers}</p>}
      <div className="mt-1 flex items-center gap-2 text-xs text-muted">
        <span className="flex-1">
          {expired
            ? l.last_error || 'Access has ended. Reconnect to keep it up to date.'
            : waiting
              ? `Waiting for you to approve Harbour in ${guide?.approveIn ?? 'the bank’s app'}.`
              : l.last_error
                ? l.last_error
                : l.last_synced_at
                  ? `Synced ${formatDistanceToNowStrict(parseISO(l.last_synced_at), { addSuffix: true })}${days !== null && days <= 14 ? ` · reconnect within ${days} days` : ''}`
                  : 'Not synced yet'}
        </span>
        {(expired || (days !== null && days <= 14)) && (
          <QuietButton onClick={reconnect} className="text-accent">
            Reconnect
          </QuietButton>
        )}
        <QuietButton onClick={disconnect}>Disconnect</QuietButton>
      </div>
    </Section>
  )
}
