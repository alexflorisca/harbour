import { useQueryClient } from '@tanstack/react-query'
import SheetHeader from '@/components/SheetHeader'
import { ChevronRight, Landmark, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type BankOption, type Link } from './api'
import { backTo, BANKS } from './banks'
import ConnectBank from './ConnectBank'
import { QuietButton, Sheet } from './shared'
import { showError } from '@/lib/showError'

const fieldClass =
  'field font-mono text-xs placeholder:font-sans placeholder:text-sm'

/** What the connect sheet is showing: the bank picker, or one bank (with the connection it renews, if any). */
export type Connecting = { bank: BankOption | null; link?: Link }

/**
 * Connecting a bank, the same way whichever bank it is: pick it, follow its few steps, and Harbour brings in the
 * history. Banks read through open banking go to their own picker.
 */
export default function Connect({ banks, links, start, onClose }: { banks: BankOption[]; links: Link[]; start: Connecting; onClose: () => void }) {
  const [bank, setBank] = useState(start.bank)
  if (bank?.connect === 'aggregator') return <ConnectBank onClose={onClose} />
  if (bank) return <ConnectDirect bank={bank} link={start.link} onClose={onClose} />
  const connected = new Set(links.map((l) => l.provider))
  const offered = banks.filter((b) => b.connect === 'aggregator' || !connected.has(b.key))

  return (
    <Sheet label="Connect a bank" onClose={onClose}>
      <SheetHeader title="Connect a bank" onClose={onClose} />
      <p className="mt-1 flex gap-1.5 text-xs text-muted">
        <ShieldCheck size={14} className="mt-px shrink-0" />
        Connections are read-only: Harbour can read balances and transactions but never move money.
      </p>
      <ul className="-mx-2 mt-3">
        {offered.map((b) => (
          <li key={b.key}>
            <button onClick={() => setBank(b)} className="flex w-full items-center gap-3 rounded-xl px-2 py-2 text-left text-sm hover:bg-raised">
              <span className="grid size-8 place-items-center rounded-lg bg-raised text-faint">
                <Landmark size={15} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate">{b.name}</span>
                <span className="block truncate text-xs text-muted">
                  {BANKS[b.key]?.how ?? (b.connect === 'aggregator' ? 'Through open banking, approved on your bank’s own site' : '')}
                </span>
              </span>
              <ChevronRight size={15} className="text-faint" />
            </button>
          </li>
        ))}
      </ul>
    </Sheet>
  )
}

/** A bank read through its own API: paste a token made there, or sign in on its page. */
function ConnectDirect({ bank, link, onClose }: { bank: BankOption; link?: Link; onClose: () => void }) {
  const qc = useQueryClient()
  const guide = BANKS[bank.key]
  const back = backTo(bank.key)
  const [token, setToken] = useState('')
  const [clientId, setClientId] = useState('')
  const [secret, setSecret] = useState('')
  const [saving, setSaving] = useState(false)
  const ready = bank.connect === 'token' ? token.trim().length >= 20 : clientId.trim().length >= 8 && secret.trim().length >= 8

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!ready || saving) return
    setSaving(true)
    try {
      if (bank.connect === 'oauth') {
        const { url } = await api.startBank(bank.key, { client_id: clientId.trim(), client_secret: secret.trim(), redirect: back, link_id: link?.id })
        window.location.href = url
        return
      }
      const got = await api.connectToken(bank.key, token.trim())
      qc.invalidateQueries({ queryKey: ['finance'] })
      toast.success(got.added ? `${bank.name} connected, with ${got.added} transactions` : `${bank.name} connected`)
      onClose()
    } catch (err) {
      showError(err)
      setSaving(false)
    }
  }

  return (
    <Sheet label={`Connect ${bank.name}`} onClose={onClose} swipeToClose={!saving && !token && !clientId && !secret}>
      <form onSubmit={submit} className="flex min-h-0 flex-col overflow-y-auto">
        <h2 className="section-title">Connect {bank.name}</h2>
        {guide && (
          <>
            <p className="mt-1 flex gap-1.5 text-xs text-muted">
              <ShieldCheck size={14} className="mt-px shrink-0" />
              {guide.promise}
            </p>
            <ol className="mt-4 list-decimal space-y-1.5 pl-5 text-sm">{guide.steps(back)}</ol>
          </>
        )}
        {bank.connect === 'token' ? (
          <textarea
            autoFocus
            value={token}
            onChange={(e) => setToken(e.target.value)}
            rows={3}
            spellCheck={false}
            autoComplete="off"
            placeholder="Personal access token"
            aria-label="Personal access token"
            className="field mt-4 resize-none font-mono text-xs break-all placeholder:font-sans placeholder:text-sm"
          />
        ) : (
          <div className="mt-4 space-y-2">
            <input
              autoFocus
              value={clientId}
              onChange={(e) => setClientId(e.target.value)}
              spellCheck={false}
              autoComplete="off"
              placeholder="Client ID"
              aria-label="Client ID"
              className={fieldClass}
            />
            <input
              value={secret}
              onChange={(e) => setSecret(e.target.value)}
              type="password"
              spellCheck={false}
              autoComplete="off"
              placeholder="Client secret"
              aria-label="Client secret"
              className={fieldClass}
            />
          </div>
        )}
        <div className="mt-4 flex justify-end gap-2">
          <QuietButton onClick={onClose}>Cancel</QuietButton>
          <button type="submit" disabled={!ready || saving} className="btn-primary">
            {saving ? (bank.connect === 'oauth' ? `Opening ${bank.name}…` : 'Bringing in your history…') : bank.connect === 'oauth' ? `Sign in with ${bank.name}` : 'Connect'}
          </button>
        </div>
      </form>
    </Sheet>
  )
}
