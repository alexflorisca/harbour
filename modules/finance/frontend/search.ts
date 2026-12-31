import { Wallet } from 'lucide-react'
import type { SearchPlace } from '@/module'
import { api } from './api'
import { money } from './format'
import { amountsHidden, dayLabel, tidy } from './ui'

const spending = (q: string) => `/money?${new URLSearchParams({ tab: 'transactions', ...(q ? { q } : {}) })}`

export const search: SearchPlace = {
  id: 'money',
  label: 'Money',
  icon: Wallet,
  on: (page) => page.pathname === '/money',
  find: async (q, { limit }) => {
    const rows = await api.transactions({ q: q || undefined, limit })
    return rows.map((t) => ({
      id: `transaction:${t.id}`,
      title: tidy(t.payee || t.description),
      detail: dayLabel(t.day),
      // Amounts hidden on Money stay hidden here.
      note: amountsHidden() ? undefined : `${t.amount > 0 ? '+' : ''}${money(Math.abs(t.amount), t.currency, true)}`,
      to: spending(q || t.payee || t.description),
    }))
  },
  more: (q) => (q ? { label: 'See all', to: spending(q) } : null),
}
