import { format } from 'date-fns'
import { Wallet } from 'lucide-react'
import { defineModule } from '@/module'
import { api } from './api'
import BankReturn from './BankReturn'
import MoneyPage from './Money'
import { search } from './search'

const finance = defineModule({
  name: 'finance',
  optional: {
    icon: Wallet,
    label: 'Money',
    description: 'Your bank accounts in one place, sorted on their own, with what’s left to spend this month.',
  },
  offline: {
    keep: [['finance']],
    download: (qc) => {
      const today = format(new Date(), 'yyyy-MM-dd')
      return qc.prefetchQuery({ queryKey: ['finance', today], queryFn: () => api.overview(today), staleTime: 5 * 60_000 })
    },
  },
  search,
  pages: [
    { path: '/money', element: <MoneyPage />, name: 'Money' },
    { path: '/money/back/:provider', element: <BankReturn />, name: 'Money' },
  ],
  links: [{ icon: Wallet, label: 'Money', key: 'm', to: '/money', position: 30, home: { row: 'Life', position: 20 }, group: 'Life', rail: true, palette: true }],
})

export default finance
