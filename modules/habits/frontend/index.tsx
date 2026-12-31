import { Sprout } from 'lucide-react'
import { defineModule } from '@/module'
import { api } from './api'
import { firstDay } from './progress'
import HabitsPage from './Habits'
import { search } from './search'

const habits = defineModule({
  name: 'habits',
  optional: { icon: Sprout, label: 'Habits', description: 'Small things you do most days, and the days you did them.' },
  offline: {
    keep: [['habits']],
    download: (qc) => {
      const since = firstDay(new Date())
      return qc.prefetchQuery({ queryKey: ['habits', since], queryFn: () => api.habits(since), staleTime: 5 * 60_000 })
    },
  },
  search,
  pages: [{ path: '/habits', element: <HabitsPage /> }],
  links: [{ icon: Sprout, label: 'Habits', key: 'i', to: '/habits', position: 35, home: { row: 'Life', position: 30 }, group: 'Life', rail: true, palette: true }],
})

export default habits
