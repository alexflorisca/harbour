import { useQueryClient } from '@tanstack/react-query'
import { format, parseISO } from 'date-fns'
import { Plus } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type Goal, type Overview, type Regular } from './api'
import Collapse from '@/components/Collapse'
import DateField from '@/components/DateField'
import { plural } from '@/lib/format'
import { money, parseMoney } from './format'
import { QuietButton, Section } from './shared'
import FormSheet, { Labelled } from '@/components/FormSheet'
import { EVERY_LABEL } from './ui'
import { showError } from '@/lib/showError'

/** The month's plan: income and payday (found on their own, changeable), the regular bills found, and goals. */
export default function Plan({ o }: { o: Overview }) {
  const qc = useQueryClient()
  const c = o.currency
  const refresh = () => qc.invalidateQueries({ queryKey: ['finance'] })
  const [editing, setEditing] = useState(false)
  const [addingGoal, setAddingGoal] = useState(false)
  const bills = o.regular.filter((r) => !r.incoming && r.kind !== 'savings' && r.kind !== 'transfer')
  const pay = o.regular.filter((r) => r.incoming && r.kind === 'income')

  const notABill = async (merchant: string, name: string) => {
    try {
      await api.setRegular(merchant, false)
    } catch (e) {
      return showError(e)
    }
    refresh()
    toast(`${name} isn’t counted as a bill`, {
      action: { label: 'Undo', onClick: () => api.setRegular(merchant, true).then(refresh, showError) },
    })
  }

  return (
    <>
      <Section title="How the month adds up" action={<QuietButton onClick={() => setEditing(true)}>Change</QuietButton>}>
        <dl className="divide-y divide-line/60 text-sm">
          <Line
            label="Income"
            hint={o.income_said ? 'As you set it' : pay.length ? `From ${pay.map((p) => p.name).join(', ')}` : 'What’s come in so far'}
            value={money(o.income, c)}
          />
          <Line
            label="Bills"
            hint={bills.length ? plural(bills.length, 'regular payment') : 'None found yet'}
            value={o.bills ? `− ${money(o.bills, c)}` : money(0, c)}
          />
          {o.set_aside > 0 && <Line label="Goals" hint="Put aside this month" value={`− ${money(o.set_aside, c)}`} />}
          <Line
            label="To spend"
            hint={`${format(parseISO(o.start), 'd MMM')} to ${format(parseISO(o.end), 'd MMM')}`}
            value={money(o.income - o.bills - o.set_aside, c)}
            strong
          />
        </dl>
        {editing && <IncomeForm o={o} onDone={() => (setEditing(false), refresh())} onClose={() => setEditing(false)} />}
        <p className="mt-2 text-xs text-muted">
          {o.payday
            ? `Your month runs from payday, the ${ordinal(o.payday)}${o.payday_said ? '' : ' (found from your pay)'}.`
            : 'Your month runs with the calendar until Harbour sees a regular pay day.'}
        </p>
      </Section>

      <Section title="Regular bills">
        {o.subscriptions_monthly > 0 && (
          <p className="text-xs text-muted tabular-nums">
            Subscriptions come to {money(o.subscriptions_monthly, c)} a month, {money(o.subscriptions_monthly * 12, c)} a year.
          </p>
        )}
        {bills.length === 0 ? (
          <p className="py-1 text-sm text-muted">Bills appear here once they’ve come round a few times.</p>
        ) : (
          <ul className="divide-y divide-line/60">
            {bills.map((b) => (
              <BillRow key={b.id} bill={b} currency={c} onNotABill={() => notABill(b.merchant, b.name)} />
            ))}
          </ul>
        )}
      </Section>

      <Section
        title="Goals"
        action={
          <QuietButton onClick={() => setAddingGoal(true)}>
            <Plus size={13} className="-mt-0.5 mr-0.5 inline" />
            New goal
          </QuietButton>
        }
      >
        {addingGoal && <GoalForm onDone={() => (setAddingGoal(false), refresh())} onCancel={() => setAddingGoal(false)} />}
        {o.goals.length === 0 && (
          <p className="py-1 text-sm text-muted">
            Saving for something? Give it an amount and a date, and Harbour sets aside what it needs each month.
          </p>
        )}
        <ul className="divide-y divide-line/60">
          {o.goals.map((g) => (
            <GoalRow key={g.id} goal={g} currency={c} onChange={refresh} />
          ))}
        </ul>
      </Section>
    </>
  )
}

/** A bill found to come round regularly. Tapping it offers to stop counting it. */
function BillRow({ bill: b, currency, onNotABill }: { bill: Regular; currency: string; onNotABill: () => void }) {
  const [open, setOpen] = useState(false)
  return (
    <li className="py-2 text-sm">
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open} className="flex w-full items-center gap-3 text-left">
        <div className="min-w-0 flex-1">
          <p className="truncate">{b.name}</p>
          <p className="text-xs text-muted tabular-nums">
            {/* Nearly every bill is monthly, so only the others say how often. */}
            {b.every !== 'month' && `${EVERY_LABEL[b.every]} · `}
            {b.next ? `Next ${format(parseISO(b.next), 'd MMM')}` : 'Nothing booked in your calendar'}
            {b.was !== null && ` · ${-b.amount > -b.was ? 'up' : 'down'} from ${money(-b.was, currency, true)}`}
          </p>
        </div>
        <span className="tabular-nums">{money(-b.amount, currency, true)}</span>
      </button>
      <Collapse open={open}>
        <div className="flex items-center gap-2 pt-2 text-xs text-muted">
          <span className="flex-1">
            Seen {b.times} times, last on {format(parseISO(b.last), 'd MMM')}.
          </span>
          <QuietButton onClick={onNotABill}>Not a bill</QuietButton>
        </div>
      </Collapse>
    </li>
  )
}

const ordinal = (n: number) =>
  `${n}${n % 10 === 1 && n !== 11 ? 'st' : n % 10 === 2 && n !== 12 ? 'nd' : n % 10 === 3 && n !== 13 ? 'rd' : 'th'}`

function Line({ label, hint, value, strong }: { label: string; hint: string; value: string; strong?: boolean }) {
  return (
    <div className="flex items-center gap-3 py-2">
      <div className="min-w-0 flex-1">
        <dt className={strong ? 'font-semibold' : ''}>{label}</dt>
        <p className="truncate text-xs text-muted">{hint}</p>
      </div>
      <dd className={strong ? 'font-semibold tabular-nums' : 'tabular-nums'}>{value}</dd>
    </div>
  )
}

function IncomeForm({ o, onDone, onClose }: { o: Overview; onDone: () => void; onClose: () => void }) {
  const [before] = useState({
    income: o.income_said ? String(o.income / 100) : '',
    payday: o.payday_said && o.payday ? String(o.payday) : '',
  })
  const [income, setIncome] = useState(before.income)
  const [payday, setPayday] = useState(before.payday)
  const save = async () => {
    const pence = income.trim() ? parseMoney(income) : null
    const day = payday.trim() ? Number(payday) : null
    if ((income.trim() && pence === null) || (day !== null && !(Number.isInteger(day) && day >= 1 && day <= 31)))
      return toast.error('Not saved: check the income and payday')
    const clear: ('income' | 'payday')[] = []
    if (pence === null) clear.push('income')
    if (day === null) clear.push('payday')
    try {
      await api.updatePlan({ ...(pence !== null && { income: pence }), ...(day !== null && { payday: day }), clear })
      onDone()
    } catch (err) {
      showError(err)
    }
  }
  return (
    <FormSheet
      title="How the month adds up"
      action="Save"
      onSubmit={save}
      onClose={onClose}
      changed={income !== before.income || payday !== before.payday}
    >
      <Labelled label="Monthly income">
        <input
          value={income}
          onChange={(e) => setIncome(e.target.value)}
          inputMode="decimal"
          placeholder={`Found: ${money(Math.max(o.income_expected, o.income_received), o.currency)}`}
          className="field"
        />
      </Labelled>
      <Labelled label="Payday">
        <input
          value={payday}
          onChange={(e) => setPayday(e.target.value)}
          inputMode="numeric"
          placeholder={o.payday ? `Found: ${o.payday}` : 'Day of the month'}
          className="field"
        />
      </Labelled>
      <p className="text-xs text-muted">Leave either empty to let Harbour work it out.</p>
    </FormSheet>
  )
}

function GoalForm({ goal, onDone, onCancel }: { goal?: Goal; onDone: () => void; onCancel: () => void }) {
  const [before] = useState({
    name: goal?.name ?? '',
    target: goal ? String(goal.target / 100) : '',
    saved: goal?.saved ? String(goal.saved / 100) : '',
    by: goal?.by_day ?? '',
  })
  const [name, setName] = useState(before.name)
  const [target, setTarget] = useState(before.target)
  const [saved, setSaved] = useState(before.saved)
  const [by, setBy] = useState(before.by)
  const submit = async () => {
    const t = parseMoney(target)
    const s = saved.trim() ? parseMoney(saved) : 0
    if (!t || s === null) return toast.error('Not saved: check the amounts')
    const fields = { name: name.trim(), target: t, saved: s, by_day: by || null }
    try {
      if (goal) await api.updateGoal(goal.id, fields)
      else await api.addGoal(fields)
      onDone()
    } catch (err) {
      showError(err)
    }
  }
  return (
    <FormSheet
      title={goal ? 'Edit goal' : 'New goal'}
      action={goal ? 'Save' : 'Add goal'}
      onSubmit={submit}
      onClose={onCancel}
      ready={!!name.trim() && !!parseMoney(target)}
      changed={name !== before.name || target !== before.target || saved !== before.saved || by !== before.by}
    >
      <Labelled label="What for">
        <input
          autoFocus={!goal}
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={80}
          placeholder="A week in Lisbon"
          className="field"
        />
      </Labelled>
      <div className="grid grid-cols-2 gap-3">
        <Labelled label="Amount">
          <input value={target} onChange={(e) => setTarget(e.target.value)} inputMode="decimal" placeholder="1,200" className="field" />
        </Labelled>
        <Labelled label="Saved so far">
          <input value={saved} onChange={(e) => setSaved(e.target.value)} inputMode="decimal" placeholder="0" className="field" />
        </Labelled>
      </div>
      <div>
        <span className="mb-1 block text-xs text-muted">By</span>
        <DateField label="By" value={by} onPick={setBy} empty="Any time" clearLabel="Any time" className="field text-left" />
      </div>
    </FormSheet>
  )
}

function GoalRow({ goal: g, currency, onChange }: { goal: Goal; currency: string; onChange: () => void }) {
  const [editing, setEditing] = useState(false)
  const share = Math.min(g.saved / g.target, 1)
  const remove = async () => {
    try {
      await api.updateGoal(g.id, { archived: true })
    } catch (e) {
      return showError(e)
    }
    onChange()
    toast(`Removed “${g.name}”`, {
      action: { label: 'Undo', onClick: () => api.updateGoal(g.id, { archived: false }).then(onChange, showError) },
    })
  }
  return (
    <li className="group py-2.5">
      <div className="flex items-baseline gap-2 text-sm">
        <button onClick={() => setEditing(true)} className="min-w-0 flex-1 truncate text-left font-medium hover:text-accent">
          {g.name}
        </button>
        <span className="text-xs text-muted tabular-nums">
          {money(g.saved, currency)} of {money(g.target, currency)}
        </span>
      </div>
      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-raised">
        <span
          className="block h-full rounded-full bg-accent transition-[width] duration-500 ease-sheet"
          style={{ width: `${share * 100}%` }}
        />
      </div>
      <div className="mt-1 flex items-center text-xs text-muted">
        <span className="flex-1">
          {share >= 1
            ? 'Reached'
            : g.monthly > 0 && g.by_day
              ? parseISO(g.by_day) < new Date()
                ? `${money(g.target - g.saved, currency)} to go, meant for ${format(parseISO(g.by_day), 'd MMM yyyy')}`
                : `${money(g.monthly, currency)} a month until ${format(parseISO(g.by_day), 'MMM yyyy')}`
              : 'No date set'}
        </span>
        <button onClick={remove} className="transition hover:text-ink on-hover">
          Remove
        </button>
      </div>
      {editing && <GoalForm goal={g} onDone={() => (setEditing(false), onChange())} onCancel={() => setEditing(false)} />}
    </li>
  )
}
