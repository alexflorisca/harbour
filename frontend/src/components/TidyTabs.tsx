import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import Tabs from './Tabs'

/** Switches between filing suggestions and duplicates, which share the Tidy up link. */
export default function TidyTabs({ current }: { current: 'organise' | 'duplicates' }) {
  const navigate = useNavigate()
  const unfiled = useQuery({ queryKey: ['unfiled'], queryFn: api.unfiled })
  const groups = useQuery({ queryKey: ['unfiled', 'groups'], queryFn: api.suggestedNotebooks })
  const duplicates = useQuery({ queryKey: ['duplicates'], queryFn: api.duplicates })
  const filing = (unfiled.data?.length ?? 0) + (groups.data?.length ?? 0)
  const dupes = duplicates.data?.length ?? 0
  return (
    <Tabs
      current={current}
      tabs={[
        { key: 'organise', label: filing ? `File ${filing}` : 'File', go: () => navigate('/tidy') },
        { key: 'duplicates', label: dupes ? `Duplicates ${dupes}` : 'Duplicates', go: () => navigate('/duplicates') },
      ]}
    />
  )
}
