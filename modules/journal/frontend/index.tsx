import { BookHeart } from 'lucide-react'
import { defineModule } from '@/module'
import { api, ENTRIES, PATTERNS } from './api'
import JournalPage, { FIRST } from './Journal'
import { search } from './search'

const journal = defineModule({
  name: 'journal',
  optional: {
    icon: BookHeart,
    label: 'Journal',
    description: 'Private entries, written or spoken, and the patterns in them. Hidden until you show them, and searched only from their own page.',
  },
  offline: {
    keep: [ENTRIES, PATTERNS],
    download: (qc) => qc.prefetchQuery({ queryKey: [...ENTRIES, FIRST], queryFn: () => api.entries(FIRST), staleTime: 5 * 60_000 }),
  },
  search,
  pages: [{ path: '/journal', element: <JournalPage />, name: 'Journal' }],
  addLinks: [{ icon: BookHeart, label: 'Journal', to: '/journal?write=1' }],
  links: [{ icon: BookHeart, label: 'Journal', key: 'j', to: '/journal', position: 40, home: false, group: 'Life', rail: true, palette: true }],
})

export default journal
