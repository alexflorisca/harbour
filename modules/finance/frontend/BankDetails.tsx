import { Check, Copy } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type Account } from './api'
import { QuietButton } from './shared'
import { copyText } from '@/lib/copy'

const sortCode = (s: string) => s.replace(/(\d{2})(?=\d)/g, '$1-')

/** An account's sort code and account number, to copy when someone needs to pay you, or a quiet way to add them. */
export function BankDetails({ account: a, onChange }: { account: Account; onChange: () => void }) {
  const [editing, setEditing] = useState(false)
  const [sort, setSort] = useState(a.sort_code)
  const [number, setNumber] = useState(a.account_number)
  const [copied, setCopied] = useState(false)
  const has = a.sort_code || a.account_number

  const copy = async () => {
    if (!(await copyText([a.sort_code && sortCode(a.sort_code), a.account_number].filter(Boolean).join(' ')))) return
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  const save = async () => {
    try {
      await api.updateAccount(a.id, { sort_code: sort.replace(/\D/g, ''), account_number: number.replace(/\D/g, '') })
      setEditing(false)
      onChange()
    } catch {
      toast.error('Check the sort code (6 digits) and account number (up to 10 digits).')
    }
  }

  if (editing)
    return (
      <div className="mt-1.5 flex items-center gap-2">
        <input
          value={sort}
          onChange={(e) => setSort(e.target.value)}
          placeholder="Sort code"
          inputMode="numeric"
          aria-label="Sort code"
          className="field field-small w-24"
        />
        <input
          value={number}
          onChange={(e) => setNumber(e.target.value)}
          placeholder="Account number"
          inputMode="numeric"
          aria-label="Account number"
          onKeyDown={(e) => e.key === 'Enter' && save()}
          className="field field-small flex-1"
        />
        <QuietButton onClick={save} className="text-accent">
          Save
        </QuietButton>
      </div>
    )
  if (!has)
    return (
      <button onClick={() => setEditing(true)} className="tap mt-0.5 text-xs text-faint hover:text-ink">
        Add sort code and account number
      </button>
    )
  return (
    <div className="mt-0.5 flex items-center gap-2 text-xs text-muted">
      <span className="tabular-nums">
        {a.sort_code && (
          <>
            Sort code <span className="text-ink">{sortCode(a.sort_code)}</span>
          </>
        )}
        {a.sort_code && a.account_number && <span className="mx-1.5">·</span>}
        {a.account_number && (
          <>
            Account <span className="text-ink">{a.account_number}</span>
          </>
        )}
      </span>
      <button
        onClick={copy}
        aria-label="Copy sort code and account number"
        title="Copy"
        className="tap press grid size-6 place-items-center rounded-full hover:bg-raised hover:text-ink"
      >
        {copied ? <Check size={12} /> : <Copy size={12} />}
      </button>
      {!a.link_id && (
        <button onClick={() => setEditing(true)} className="hover:text-ink">
          Edit
        </button>
      )}
    </div>
  )
}
