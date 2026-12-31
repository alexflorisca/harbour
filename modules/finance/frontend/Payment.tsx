import { useQuery, useQueryClient } from '@tanstack/react-query'
import { row } from '@/lib/rows'
import SheetHeader from '@/components/SheetHeader'
import { format, parseISO } from 'date-fns'
import { ChevronRight, ReceiptText, Search, ShieldCheck, Undo2 } from 'lucide-react'
import { useDeferredValue, useState, type ReactNode } from 'react'
import { openInside } from '@/lib/openLink'
import { toast } from 'sonner'
import { howLong, when } from '@/components/receipt/draft'
import { showError } from '@/lib/showError'
import { api, type PaymentReceipt, type Transaction } from './api'
import { money } from './format'
import { QuietButton, Sheet } from './shared'
import { dayLabel, hideAmountsClass, tidy } from './ui'

/** One payment, with its receipt: what was bought, the last day to return it and the end of its warranty. Without
 *  one, the likeliest receipts to choose from. */
export function PaymentSheet({ payment: t, hidden, onClose }: { payment: Transaction; hidden: boolean; onClose: () => void }) {
  const qc = useQueryClient()
  const name = tidy(t.payee || t.description)
  const said = tidy(t.description)

  const choose = async (receipt: string | null, done?: string) => {
    try {
      await api.chooseReceipt(t.id, receipt)
      if (done) toast(done, { action: { label: 'Undo', onClick: () => void choose(t.receipt_id) } })
      await qc.invalidateQueries({ queryKey: ['finance'] })
      qc.invalidateQueries({ queryKey: ['payment-receipts'] })
    } catch (e) {
      showError(e)
    }
  }

  return (
    <Sheet label={name} onClose={onClose}>
      <div data-hide-amounts={hidden || undefined} className={`flex min-h-0 flex-col ${hideAmountsClass}`}>
        <SheetHeader
          title={name}
          detail={[dayLabel(t.day), t.account, said !== name && said].filter(Boolean).join(' · ')}
          onClose={onClose}
        />
        <p className="mt-3 text-2xl font-semibold tracking-tight tabular-nums">
          {t.amount > 0 ? '+' : ''}
          {money(Math.abs(t.amount), t.currency, true)}
        </p>
        {t.receipt ? (
          <Receipt receipt={t.receipt} paid={-t.amount} onRemove={() => choose('', 'Receipt taken off this payment')} />
        ) : (
          t.amount < 0 && <Choices payment={t} onPick={(r) => choose(r.id, 'Receipt added to this payment')} />
        )}
      </div>
    </Sheet>
  )
}

function Receipt({ receipt: r, paid, onRemove }: { receipt: PaymentReceipt; paid: number; onRemove: () => void }) {
  const dates = [
    { label: 'Return by', icon: <Undo2 size={14} />, iso: r.return_by },
    { label: 'Warranty until', icon: <ShieldCheck size={14} />, iso: r.warranty_until },
  ].filter((d) => when(d.iso))
  return (
    <div className="mt-4 min-h-0 overflow-y-auto">
      <ReceiptRow receipt={r} total={r.amount !== paid} />
      {!!dates.length && (
        <div className="mt-2 grid grid-cols-2 gap-2">
          {dates.map((d) => (
            <DateFact key={d.label} {...d} />
          ))}
        </div>
      )}
      <QuietButton onClick={onRemove} className="mt-3 -ml-3">
        Not the right receipt
      </QuietButton>
    </div>
  )
}

function DateFact({ label, icon, iso }: { label: string; icon: ReactNode; iso: string }) {
  return (
    <div className="rounded-2xl bg-raised p-3">
      <p className="flex items-center gap-1.5 text-xs text-muted">
        {icon} {label}
      </p>
      <p className="mt-1 text-sm font-semibold">{format(parseISO(iso), 'd MMM yyyy')}</p>
      <p className="mt-0.5 text-xs text-muted">{howLong(iso)}</p>
    </div>
  )
}

/** What was bought, in a few words: "Kettle and 2 more". */
function bought(r: PaymentReceipt): string {
  if (!r.what.length) return ''
  return r.what.length === 1 ? r.what[0] : `${r.what[0]} and ${r.what.length - 1} more`
}

/** A receipt in one row. Tapping it opens the whole receipt, or picks it when choosing. `total` shows what it came to,
 *  for when that isn't what was paid: another currency, or an order charged in parts. */
function ReceiptRow({ receipt: r, total, onPick }: { receipt: PaymentReceipt; total?: boolean; onPick?: () => void }) {
  const day = r.day && dayLabel(r.day)
  return (
    <button
      {...row()}
      onClick={onPick ?? (() => openInside(`/?item=${r.id}`, true))}
      className="press flex w-full items-center gap-3 rounded-2xl bg-raised p-3 text-left transition hover:bg-accent-soft"
    >
      <ReceiptText size={18} className="shrink-0 text-accent" />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium">{bought(r) || r.shop || r.title}</span>
        <span className="block truncate text-xs text-muted">
          {[(bought(r) && r.shop) || (!onPick && 'Receipt'), day].filter(Boolean).join(' · ')}
          {total && r.total && <span className="tabular-nums"> · {r.total}</span>}
        </span>
      </span>
      {!onPick && <ChevronRight size={16} className="shrink-0 text-faint" />}
    </button>
  )
}

function Choices({ payment, onPick }: { payment: Transaction; onPick: (r: PaymentReceipt) => void }) {
  const [finding, setFinding] = useState(false)
  const [q, setQ] = useState('')
  const typed = useDeferredValue(q.trim())
  const { data } = useQuery({
    queryKey: ['payment-receipts', payment.id, typed],
    queryFn: () => api.receiptsFor(payment.id, typed),
    placeholderData: (last) => last,
  })
  if (!data) return null
  const shown = finding ? data : data.filter((r) => r.likely).slice(0, 3)
  return (
    <div className="mt-4 flex min-h-0 flex-col">
      {finding ? (
        <label className="flex items-center gap-2 rounded-xl bg-raised px-3 py-2 text-sm">
          <Search size={15} className="text-faint" />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            autoFocus
            data-list-search
            enterKeyHint="search"
            placeholder="Find a receipt"
            aria-label="Find a receipt"
            className="min-w-0 flex-1 bg-transparent placeholder:text-faint focus:outline-none"
          />
        </label>
      ) : (
        <p className="text-sm text-muted">{shown.length ? 'Is it one of these receipts?' : 'No receipt found for this payment.'}</p>
      )}
      {finding && !shown.length && <p className="py-4 text-center text-sm text-muted">No receipts match.</p>}
      {!!shown.length && (
        <ul className="mt-2 min-h-0 space-y-2 overflow-y-auto">
          {shown.map((r) => (
            <li key={r.id}>
              <ReceiptRow receipt={r} total onPick={() => onPick(r)} />
            </li>
          ))}
        </ul>
      )}
      {!finding && !!data.length && (
        <QuietButton onClick={() => setFinding(true)} className="mt-2 -ml-3 self-start">
          Find a receipt
        </QuietButton>
      )}
    </div>
  )
}
