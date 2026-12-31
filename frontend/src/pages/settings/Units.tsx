import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Scale } from 'lucide-react'
import { api, type Capabilities, type Units } from '../../api'
import Tabs from '../../components/Tabs'
import { showError } from '../../lib/showError'
import { Card } from './parts'

export function UnitsCard() {
  const qc = useQueryClient()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const show = (units: Units) => qc.setQueryData<Capabilities>(['capabilities'], (c) => c && { ...c, units })
  const change = useMutation({
    mutationFn: api.setUnits,
    onMutate: show,
    onSuccess: ({ units }) => {
      show(units)
      // The shopping list is written in them.
      void qc.invalidateQueries({ queryKey: ['tasks'] })
    },
    onError: (e) => {
      void qc.invalidateQueries({ queryKey: ['capabilities'] })
      showError(e)
    },
  })
  return (
    <Card icon={<Scale size={18} />} title="Units" description="For amounts in recipes and what your meals put on the shopping list.">
      <Tabs
        label="Units"
        current={caps.data?.units ?? 'metric'}
        tabs={[
          { key: 'metric', label: 'Metric (g, ml)', go: () => change.mutate('metric') },
          { key: 'imperial', label: 'Imperial (oz, cups)', go: () => change.mutate('imperial') },
        ]}
      />
    </Card>
  )
}
