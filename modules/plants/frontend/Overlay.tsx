import { useQueryClient } from '@tanstack/react-query'
import { PlaceholderRows } from '@/components/Placeholder'
import SheetHeader from '@/components/SheetHeader'
import Sheet from '@/components/Sheet'
import { renamed } from '@/lib/mentions'
import { PlantSheet } from './PlantCard'
import { KEY, usePlants, useSetPlant } from './usePlants'

/** The plant a link inside Harbour leads to, to open over the page the link is on. */
export function opens(href: string): Record<string, string> | null {
  const u = new URL(href, window.location.origin)
  const id = u.origin === window.location.origin && u.pathname === '/plants' ? u.searchParams.get('plant') : null
  return id ? { plant: id } : null
}

/** A plant, over whatever page it was tapped on. */
export function OpenPlant({ id, onClose }: { id: string; onClose: () => void }) {
  const qc = useQueryClient()
  const plants = usePlants(true)
  const setPlant = useSetPlant()
  const plant = plants.data?.find((p) => p.id === id)
  if (plant)
    return (
      <PlantSheet
        plant={plant}
        onClose={onClose}
        onChange={setPlant}
        onRemoved={() => {
          onClose()
          void qc.invalidateQueries({ queryKey: KEY })
          void renamed(qc)
        }}
      />
    )
  // One added since the list was last fetched arrives with it.
  const looking = plants.isPending || plants.isFetching
  return (
    <Sheet label="Plant" onClose={onClose}>
      <SheetHeader title={looking ? 'Opening…' : 'Can’t open this plant'} onClose={onClose} />
      {looking ? (
        <PlaceholderRows rows={2} lines={1} />
      ) : (
        <p className="mt-1 text-sm text-muted">
          {plants.isError ? (plants.error as Error).message : 'It isn’t among your plants any more.'}
        </p>
      )}
    </Sheet>
  )
}
