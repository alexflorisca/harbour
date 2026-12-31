import { Leaf } from 'lucide-react'
import { loaded, says } from '@/lib/search'
import type { SearchPlace } from '@/module'
import { api } from './api'
import { checkLabel } from './check'
import { Picture } from './PlantCard'

export const search: SearchPlace = {
  id: 'plants',
  label: 'Plants',
  icon: Leaf,
  on: (page) => page.pathname === '/plants',
  find: async (q, { qc, limit }) => {
    const all = await loaded(qc, ['plants'], api.plants)
    return all
      .filter((p) => says(q, p.name, p.scientific))
      .slice(0, limit)
      .map((p) => ({
        id: `plant:${p.id}`,
        title: p.name,
        detail: checkLabel(p.next_check) || p.scientific,
        picture: <Picture plant={p} className="size-10 rounded-lg" />,
        to: `/plants?plant=${p.id}`,
      }))
  },
}
