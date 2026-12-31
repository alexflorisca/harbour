import { useQuery, useQueryClient } from '@tanstack/react-query'
import { renamed } from '@/lib/mentions'
import { api, type Plant } from './api'

export const KEY = ['plants']

export const usePlants = (wanted = true) =>
  useQuery({
    queryKey: KEY,
    queryFn: api.plants,
    enabled: wanted,
    // Care is looked up after a plant is added; keep asking until it has arrived.
    refetchInterval: (q) => (q.state.data?.some((p) => !p.care && p.name !== 'New plant') ? 2500 : false),
  })

/** Shows a plant as it was just saved, here and on the pages with its watering task or its name. */
export function useSetPlant() {
  const qc = useQueryClient()
  return (p: Plant) => {
    qc.setQueryData<Plant[]>(KEY, (list) => list?.map((x) => (x.id === p.id ? p : x)))
    void renamed(qc)
  }
}
