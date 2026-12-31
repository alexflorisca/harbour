import { Leaf } from 'lucide-react'
import { defineModule } from '@/module'
import { api } from './api'
import PlantsPage from './Plants'
import { OpenPlant, opens } from './Overlay'
import { search } from './search'

const plants = defineModule({
  name: 'plants',
  optional: { icon: Leaf, label: 'Plants', description: 'Your plants from a photo, with how to care for each and a reminder to water it.' },
  offline: { keep: [['plants']], download: (qc) => qc.prefetchQuery({ queryKey: ['plants'], queryFn: api.plants, staleTime: 5 * 60_000 }) },
  search,
  opens,
  over: { plant: { View: OpenPlant } },
  pages: [{ path: '/plants', element: <PlantsPage />, name: 'Plants' }],
  links: [{ icon: Leaf, label: 'Plants', key: 'p', to: '/plants', position: 25, home: { row: 'Life', position: 0 }, group: 'Life', rail: true, palette: true }],
})

export default plants
