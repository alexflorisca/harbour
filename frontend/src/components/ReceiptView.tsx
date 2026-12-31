import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { format, parseISO } from 'date-fns'
import { CreditCard, ExternalLink, FileText, Hash, Phone, Plus, ReceiptText, ShieldCheck, Undo2, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { api, type Item, type ReceiptIn } from '../api'
import { phonesIn } from '../lib/phones'
import type { ReceiptDoc } from '../lib/receipt'
import { showError } from '../lib/showError'
import { useLatest } from '../lib/useLatest'
import { DateCard } from './receipt/DateCard'
import { ScanModal } from './receipt/ScanModal'
import { draftOf } from './receipt/draft'
import { FIELD, enterLeaves, Section, Chip, DateText } from './receipt/parts'
import { sayDone } from '../lib/undo'

/** What there is to save: lines and notes still blank aren't. */
const written = (r: ReceiptIn): ReceiptIn => ({
  ...r,
  lines: r.lines.filter((l) => l.what.trim() || l.price.trim()),
  notes: r.notes.filter((n) => n.trim()),
})

/** A receipt laid out the same way whichever shop it came from: the title, shop, date and total at the top, what
 *  was bought, then the dates that matter later (last day to return, and end of warranty when the receipt
 *  gives one) with how long is left.
 *  Every part is edited where it is shown, and saved when it is left. */
export default function ReceiptView({ item, receipt, onTitle }: { item: Item; receipt: ReceiptDoc; onTitle: (title: string) => void }) {
  const qc = useQueryClient()
  const scan = item.files.find((f) => f.role === 'original')
  const searchable = item.files.find((f) => f.role === 'searchable')
  const [showScan, setShowScan] = useState(false)
  // What is on screen. It is not reset from the saved note, so a save landing mid-typing can't undo keystrokes.
  const [draft, setDraft] = useState(() => draftOf(receipt))
  const [notes, setNotes] = useState(() => receipt.notes.join('\n'))
  // The notes are a box to type in, which can't hold a link, so numbers in them are called from a button below.
  const phones = phonesIn(notes)
  // What modules have that goes with it: the payment, when there is Money.
  const { data: paid = [], isLoading: matching } = useQuery({
    queryKey: ['receipt-with', item.id, item.updated_at],
    queryFn: () => api.goesWithReceipt(item.id),
    refetchOnMount: 'always',
    // Every save asks again; what was found stays meanwhile.
    placeholderData: (was, asked) => (asked?.queryKey[1] === item.id ? was : undefined),
  })
  const [title, setTitle] = useState(item.title)
  const saved = useRef(JSON.stringify(written(draftOf(receipt))))
  const savedTitle = useRef(item.title)
  const queue = useRef(Promise.resolve())
  // The line just added with Add item, which takes the typing.
  const [added, setAdded] = useState(-1)

  // Under the same key as a note's other saves, so whatever waits for those waits for this.
  const { mutateAsync } = useMutation({
    mutationKey: ['save', item.id],
    mutationFn: (next: ReceiptIn) => api.saveReceipt(item.id, next),
    networkMode: 'always',
  })
  const send = (all: ReceiptIn, done?: string) => {
    const next = written(all)
    const sent = JSON.stringify(next)
    if (sent === saved.current) return
    saved.current = sent
    queue.current = queue.current.then(async () => {
      try {
        const updated = await mutateAsync(next)
        qc.setQueryData(['item', item.id], updated)
        qc.invalidateQueries({ queryKey: ['reminders'] })
        qc.invalidateQueries({ queryKey: ['items'] })
        if (updated.title_is_auto) {
          savedTitle.current = updated.title
          setTitle(updated.title)
        }
        if (done) toast.success(done)
      } catch (e) {
        saved.current = ''
        showError(e)
      }
    })
  }
  const save = (next: ReceiptIn, done?: string) => {
    setDraft(next)
    send(next, done)
  }
  /** Change a field as it is typed; `save` it when the field is left. */
  const set = (changes: Partial<ReceiptIn>) => setDraft((d) => ({ ...d, ...changes }))
  const setLine = (i: number, changes: Partial<ReceiptIn['lines'][number]>) =>
    set({ lines: draft.lines.map((l, j) => (j === i ? { ...l, ...changes } : l)) })
  const commit = () => save(draft)
  const now = useLatest(draft)
  const removeLine = (i: number) => {
    const line = draft.lines[i]
    save({ ...draft, lines: draft.lines.filter((_, j) => j !== i) })
    if (!line.what && !line.price) return
    const back = async () => {
      // Among whatever has been typed since.
      const lines = [...now.current.lines]
      lines.splice(i, 0, line)
      save({ ...now.current, lines })
    }
    sayDone(`Removed ${line.what || line.price}`, back, () => {})
  }

  // Named by itself after its shop and total, which are both on the page already: only the shop is said, and only once.
  const named =
    !!draft.shop &&
    title === item.title &&
    (item.title_is_auto ? title.startsWith(draft.shop) : title === [draft.shop, draft.total].filter(Boolean).join(' · '))

  const saveTitle = () => {
    const t = title.trim()
    if (t && t !== item.title) {
      savedTitle.current = title
      onTitle(t)
    } else setTitle(item.title)
  }

  // Going elsewhere without leaving the field, as a keyboard shortcut does, still saves it.
  const leave = useLatest(() => {
    send({ ...draft, notes: notes.split('\n') })
    if (title.trim() && title !== savedTitle.current) onTitle(title.trim())
  })
  useEffect(() => () => leave.current(), [leave])

  return (
    <div className="mx-auto max-w-2xl px-4 pt-5 pb-[calc(4rem+env(safe-area-inset-bottom))] md:px-8 md:pt-8">
      <div className="rounded-3xl border border-line bg-bg p-5 shadow-card md:p-7">
        <div className="flex flex-wrap items-start gap-3">
          <div className="grid size-11 shrink-0 place-items-center rounded-2xl bg-accent-soft text-accent">
            <ReceiptText size={22} />
          </div>
          <div className="min-w-0 flex-1 basis-32">
            <textarea
              rows={1}
              value={named ? draft.shop : title}
              onChange={(e) => setTitle(e.target.value.replace(/\n/g, ' '))}
              onBlur={saveTitle}
              enterKeyHint="done"
              onKeyDown={enterLeaves}
              data-note-title
              placeholder="Receipt"
              aria-label="Title"
              className={clsx(
                FIELD,
                'block field-sizing-content w-[calc(100%+0.5rem)] resize-none text-xl leading-tight font-bold tracking-tight',
              )}
            />
            <div className="flex flex-wrap items-center gap-x-2 text-sm text-muted">
              {!named && (
                <>
                  <input
                    value={draft.shop}
                    onChange={(e) => set({ shop: e.target.value })}
                    onBlur={commit}
                    enterKeyHint="done"
                    onKeyDown={enterLeaves}
                    placeholder="Shop"
                    aria-label="Shop"
                    size={Math.max(4, draft.shop.length + 1)}
                    className={clsx(FIELD, 'max-w-full [field-sizing:content]')}
                  />
                </>
              )}
              <DateText iso={draft.date} onChange={(date) => save({ ...draft, date })} />
            </div>
          </div>
          <div className="ml-auto text-right">
            <div className="group-label">Total</div>
            <input
              value={draft.total}
              onChange={(e) => set({ total: e.target.value })}
              onBlur={commit}
              enterKeyHint="done"
              onKeyDown={enterLeaves}
              placeholder="–"
              aria-label="Total"
              size={Math.max(3, draft.total.length)}
              className={clsx(FIELD, 'text-right text-2xl font-bold tabular-nums [field-sizing:content]')}
            />
          </div>
        </div>

        <div className="mt-4 flex flex-wrap gap-2 text-sm">
          <Chip icon={<Hash size={13} />} label="Order">
            <input
              value={draft.order}
              onChange={(e) => set({ order: e.target.value })}
              onBlur={commit}
              enterKeyHint="done"
              onKeyDown={enterLeaves}
              placeholder="–"
              aria-label="Order"
              size={Math.max(2, draft.order.length)}
              className="bg-transparent font-medium outline-none [field-sizing:content] placeholder:text-faint"
            />
          </Chip>
          <Chip icon={<CreditCard size={13} />} label="Paid with">
            <input
              value={draft.paid_with}
              onChange={(e) => set({ paid_with: e.target.value })}
              onBlur={commit}
              enterKeyHint="done"
              onKeyDown={enterLeaves}
              placeholder="–"
              aria-label="Paid with"
              size={Math.max(2, draft.paid_with.length)}
              className="bg-transparent font-medium outline-none [field-sizing:content] placeholder:text-faint"
            />
          </Chip>
        </div>

        <Section title="Items">
          <ul className="divide-y divide-line/70">
            {draft.lines.map((l, i) => (
              <li key={i} className="group flex items-baseline gap-3 py-1.5 text-[0.9375rem]">
                <textarea
                  rows={1}
                  value={l.what}
                  onChange={(e) => setLine(i, { what: e.target.value.replace(/\n/g, ' ') })}
                  onBlur={commit}
                  enterKeyHint="done"
                  onKeyDown={enterLeaves}
                  autoFocus={i === added}
                  placeholder="What was bought"
                  aria-label="Item"
                  className={clsx(FIELD, 'field-sizing-content min-w-0 flex-1 resize-none')}
                />
                <input
                  value={l.price}
                  onChange={(e) => setLine(i, { price: e.target.value })}
                  onBlur={commit}
                  enterKeyHint="done"
                  onKeyDown={enterLeaves}
                  placeholder="Price"
                  aria-label="Price"
                  className={clsx(FIELD, 'w-24 shrink-0 text-right tabular-nums text-muted')}
                />
                <button
                  onClick={() => removeLine(i)}
                  aria-label="Remove item"
                  title="Remove item"
                  className="tap grid size-6 shrink-0 self-center place-items-center rounded-full text-faint hover:bg-raised hover:text-ink on-hover"
                >
                  <X size={14} />
                </button>
              </li>
            ))}
            <li className="py-1.5">
              <button
                onClick={() => {
                  setAdded(draft.lines.length)
                  set({ lines: [...draft.lines, { what: '', price: '' }] })
                }}
                className="press tap flex items-center gap-1.5 py-0.5 text-sm text-muted hover:text-ink"
              >
                <Plus size={14} /> Add item
              </button>
            </li>
            {draft.total && draft.lines.length > 0 && (
              <li className="flex items-baseline gap-3 pt-3 text-[0.9375rem] font-semibold">
                <span className="flex-1">Total</span>
                <span className="tabular-nums">{draft.total}</span>
                <span className="size-6 shrink-0" />
              </li>
            )}
          </ul>
        </Section>

        {/* Once it's known whether a payment goes with it, so the dates don't move down when one does. */}
        {!matching && (
          <>
            {paid.length > 0 && (
              <Section title="Payment">
                <ul className="space-y-2">
                  {paid.map((p) => (
                    <li key={p.link}>
                      <Link
                        to={p.link}
                        className="press flex items-center gap-3 rounded-2xl bg-raised p-3 text-sm transition hover:bg-accent-soft"
                      >
                        <CreditCard size={18} className="shrink-0 text-accent" />
                        <span className="min-w-0 flex-1 truncate font-medium">{p.text}</span>
                        <span className="shrink-0 text-xs text-muted">{format(parseISO(p.day), 'd MMM yyyy')}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </Section>
            )}

            <Section title="Dates">
              <div className="grid gap-2 sm:grid-cols-2">
                <DateCard
                  icon={<Undo2 size={16} />}
                  label="Return by"
                  iso={draft.return_by}
                  empty="No return date"
                  onChange={(return_by) => save({ ...draft, return_by })}
                />
                {draft.warranty_until && (
                  <DateCard
                    icon={<ShieldCheck size={16} />}
                    label="Warranty until"
                    iso={draft.warranty_until}
                    empty="No warranty"
                    onChange={(warranty_until) => save({ ...draft, warranty_until }, warranty_until ? undefined : 'Warranty removed')}
                  />
                )}
              </div>
            </Section>

            <Section title="Notes">
              <textarea
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                onBlur={() => save({ ...draft, notes: notes.split('\n') })}
                placeholder="Add a note"
                aria-label="Notes"
                rows={Math.max(1, notes.split('\n').length)}
                className={clsx(FIELD, 'block w-full resize-none text-sm leading-relaxed text-muted')}
              />
            </Section>

            {(scan || receipt.source || phones.length > 0) && (
              <div className="mt-6 flex flex-wrap items-center gap-2 border-t border-line pt-4">
                {scan && (
                  <button onClick={() => setShowScan(true)} className="btn-soft">
                    <FileText size={14} /> Show the scan
                  </button>
                )}
                {phones.map((p) => (
                  <a key={p.href} href={p.href} className="btn-soft">
                    <Phone size={14} /> Call {p.text}
                  </a>
                ))}
                {receipt.source && (
                  <a href={receipt.source.href || undefined} target="_blank" rel="noreferrer" className="btn-soft">
                    <ExternalLink size={14} /> Open in {receipt.source.label}
                  </a>
                )}
              </div>
            )}
          </>
        )}
      </div>

      {showScan && scan && <ScanModal scan={scan} searchable={searchable} onClose={() => setShowScan(false)} />}
    </div>
  )
}
