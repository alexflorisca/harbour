import { useQueryClient } from '@tanstack/react-query'
import { FileUp } from 'lucide-react'
import { useRef, useState } from 'react'
import { toast } from 'sonner'
import Choose from '@/components/Choose'
import { plural } from '@/lib/format'
import { api, type Account } from './api'
import { money, parseMoney } from './format'
import { QuietButton } from './shared'
import FormSheet, { Labelled } from '@/components/FormSheet'
import { showError } from '@/lib/showError'
import { BankDetails } from './BankDetails'

const KINDS: [Account['kind'], string][] = [
  ['current', 'Current'],
  ['savings', 'Savings'],
  ['credit', 'Credit card'],
  ['cash', 'Cash'],
  ['investment', 'Investments'],
  ['loan', 'Loan'],
]

export function ManualRow({ account: a, onChange }: { account: Account; onChange: () => void }) {
  const file = useRef<HTMLInputElement>(null)
  const [balance, setBalance] = useState<string | null>(null)
  const upload = async (f: File) => {
    try {
      const got = await api.importStatement(a.id, f)
      toast(got.added ? `Added ${plural(got.added, 'transaction')}` : `Nothing new: all ${got.found} were already here`, {
        description: got.balance !== null ? `Balance set to ${money(got.balance, a.currency, true)} from the statement.` : undefined,
      })
      onChange()
    } catch (e) {
      showError(e)
    }
  }
  const saveBalance = async () => {
    if (balance === null) return
    const pence = parseMoney(balance)
    if (pence === null && balance.trim()) return void toast.error('Not saved: check the amount')
    setBalance(null)
    if (pence === null || pence === a.balance) return
    try {
      await api.updateAccount(a.id, { balance: pence })
      onChange()
    } catch (e) {
      showError(e)
    }
  }
  const hide = async () => {
    try {
      await api.updateAccount(a.id, { hidden: true })
    } catch (e) {
      return showError(e)
    }
    onChange()
    toast(`Hid ${a.name}`, {
      action: { label: 'Undo', onClick: () => api.updateAccount(a.id, { hidden: false }).then(onChange, showError) },
    })
  }
  return (
    <li className="group py-2.5 text-sm">
      <div className="flex items-center gap-3">
        <span className="min-w-0 flex-1 truncate">{a.name}</span>
        {balance === null ? (
          <button
            onClick={() => setBalance(a.balance === null ? '' : String(a.balance / 100))}
            className="tabular-nums hover:text-accent"
            title="Change balance"
          >
            {a.balance === null ? 'Set balance' : money(a.balance, a.currency, true)}
          </button>
        ) : (
          <input
            autoFocus
            value={balance}
            onChange={(e) => setBalance(e.target.value)}
            onBlur={saveBalance}
            onKeyDown={(e) => (e.key === 'Enter' ? saveBalance() : e.key === 'Escape' && (e.preventDefault(), setBalance(null)))}
            inputMode="decimal"
            enterKeyHint="done"
            aria-label="Balance"
            className="field field-small w-24 text-right"
          />
        )}
      </div>
      <BankDetails account={a} onChange={onChange} />
      <div className="mt-1 flex items-center gap-1 text-xs text-muted">
        <span className="flex-1">{a.transactions ? plural(a.transactions, 'transaction') : 'No transactions yet'}</span>
        <input
          ref={file}
          type="file"
          accept=".csv,.ofx,.qfx,text/csv"
          hidden
          onChange={(e) => (e.target.files?.[0] && upload(e.target.files[0]), (e.target.value = ''))}
        />
        <QuietButton onClick={() => file.current?.click()}>
          <FileUp size={12} className="-mt-0.5 mr-1 inline" />
          Import statement
        </QuietButton>
        <QuietButton onClick={hide} className="on-hover">
          Hide
        </QuietButton>
      </div>
    </li>
  )
}

export function AddAccount({ onDone }: { onDone: () => void }) {
  const qc = useQueryClient()
  const [name, setName] = useState('')
  const [kind, setKind] = useState<Account['kind']>('current')
  const [balance, setBalance] = useState('')
  const submit = async () => {
    const pence = balance.trim() ? parseMoney(balance) : null
    if (balance.trim() && pence === null) return void toast.error('Not saved: check the balance')
    try {
      await api.addAccount({ name: name.trim(), kind, balance: pence })
      qc.invalidateQueries({ queryKey: ['finance'] })
      onDone()
    } catch (err) {
      showError(err)
    }
  }
  return (
    <FormSheet
      title="New account"
      action="Add account"
      onSubmit={submit}
      onClose={onDone}
      ready={!!name.trim()}
      changed={!!(name || balance) || kind !== 'current'}
    >
      <Labelled label="Name">
        <input
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={80}
          placeholder="Joint account"
          className="field"
        />
      </Labelled>
      <Labelled label="Kind">
        <Choose label="Kind" value={kind} options={KINDS.map(([value, label]) => ({ value, label }))} onChange={setKind} />
      </Labelled>
      <Labelled label="Balance">
        <input value={balance} onChange={(e) => setBalance(e.target.value)} inputMode="decimal" placeholder="Optional" className="field" />
      </Labelled>
      <p className="text-xs text-muted">Then import a CSV or OFX statement from your bank to bring in its transactions.</p>
    </FormSheet>
  )
}
