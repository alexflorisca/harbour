import { Sprout } from 'lucide-react'
import { loaded, says } from '@/lib/search'
import type { SearchPlace } from '@/module'
import { api } from './api'
import { firstDay } from './HabitRow'
import { cueLine } from './times'

export const search: SearchPlace = {
  id: 'habits',
  label: 'Habits',
  icon: Sprout,
  on: (page) => page.pathname === '/habits',
  find: async (q, { qc, limit }) => {
    const since = firstDay(new Date())
    const all = await loaded(qc, ['habits', since], () => api.habits(since))
    return all
      .filter((h) => says(q, h.name, h.cue))
      .slice(0, limit)
      .map((h) => ({ id: `habit:${h.id}`, title: h.name, detail: h.cue && cueLine(h.cue), to: `/habits?habit=${h.id}` }))
  },
}
