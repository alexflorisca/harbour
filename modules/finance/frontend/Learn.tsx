import { useQueryClient } from '@tanstack/react-query'
import { Check, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type Category, type Unsure } from './api'
import { money } from './format'
import { CategorySheet, Section } from './shared'
import { showError } from '@/lib/showError'

/** Names for the answers, worded for the question "what is this?". */
const ANSWER: Record<string, string> = {
  transfer: 'Between my accounts',
  bills: 'Shared bills',
  other: 'Leave as Other',
}

/**
 * A few questions about where the most money went that Harbour couldn't place. One tap sorts every payment from that
 * place, past and future, and the question doesn't come back.
 */
export default function Learn({ unsure, categories, currency }: { unsure: Unsure[]; categories: Category[]; currency: string }) {
  const qc = useQueryClient()
  const [done, setDone] = useState<string[]>([])
  const [picking, setPicking] = useState<Unsure | null>(null)
  const label = (key: string) => ANSWER[key] ?? categories.find((c) => c.key === key)?.label ?? key
  const shown = unsure.filter((u) => !done.includes(u.merchant))

  const answer = async (u: Unsure, category: string) => {
    setPicking(null)
    setDone((d) => [...d, u.merchant])
    try {
      await api.sortPlace(u, category)
      if (category !== 'other')
        toast(`${u.name}: ${label(category)}`, {
          description: u.count > 1 ? `All ${u.count} payments, and any to come.` : 'And any to come.',
        })
      // Let the tick show before the card's numbers change underneath it.
      setTimeout(() => qc.invalidateQueries({ queryKey: ['finance'] }), 600)
    } catch (e) {
      setDone((d) => d.filter((m) => m !== u.merchant))
      showError(e)
    }
  }

  if (!shown.length && !done.length) return null
  return (
    <Section title="Help Money learn" action={<Sparkles size={14} className="text-accent" />}>
      <p className="text-xs text-muted">Harbour couldn’t place these. One answer sorts every payment from there.</p>
      <ul className="mt-1 divide-y divide-line/60">
        {unsure.map((u) => {
          const answered = done.includes(u.merchant)
          return (
            <li key={u.merchant} className="py-2.5">
              <div className="flex items-baseline gap-2 text-sm">
                <span className="min-w-0 flex-1 truncate font-medium">{u.name}</span>
                {answered ? (
                  <Check size={15} strokeWidth={3} className="animate-tick self-center text-accent" />
                ) : (
                  <span className="text-xs text-muted tabular-nums">
                    {u.count > 1 ? `${u.count} payments · ` : ''}
                    {money(u.total, currency)}
                  </span>
                )}
              </div>
              {!answered && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {u.suggest.map((key) => (
                    <button key={key} onClick={() => answer(u, key)} className="pill">
                      {label(key)}
                    </button>
                  ))}
                  <button onClick={() => setPicking(u)} className="btn-text btn-small">
                    Something else
                  </button>
                </div>
              )}
            </li>
          )
        })}
      </ul>
      {picking && (
        <CategorySheet
          categories={categories}
          current="other"
          title={picking.name}
          onPick={(key) => answer(picking, key)}
          onClose={() => setPicking(null)}
        />
      )}
    </Section>
  )
}
