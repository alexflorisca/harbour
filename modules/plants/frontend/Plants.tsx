import { useQueryClient } from '@tanstack/react-query'
import { Camera as CameraIcon, ImagePlus, KeyRound, Leaf } from 'lucide-react'
import { useRef, useState } from 'react'
import { toast } from 'sonner'
import { EmptyState } from '@/components/EmptyState'
import Loading from '@/components/Loading'
import { useAddHere } from '@/lib/addHere'
import { tap } from '@/lib/haptics'
import { newId } from '@/lib/newId'
import { useScrolledHairline } from '@/lib/scrolled'
import { api, type Plant } from './api'
import Camera, { canUseCamera } from './Camera'
import PageHeader, { HeaderButton } from '@/components/PageHeader'
import { due } from './check'
import { PlantCard } from './PlantCard'
import { Sources } from './Sources'
import { KEY, usePlants, useSetPlant } from './usePlants'

/** A photo being named, shown in the list until the plant it becomes arrives. */
interface Naming {
  id: string
  url: string
}

/**
 * Plants at home: a photo names each one, the count of each is a tap away, and opening one shows how to care for it.
 * A repeating task on the Plants list says when to check the soil, so watering shows up with everything else to do.
 */
export default function PlantsPage() {
  const { hairline, onScroll } = useScrolledHairline()
  const qc = useQueryClient()
  const plants = usePlants()
  const [openId, setOpenId] = useState<string | null>(null)
  const [naming, setNaming] = useState<Naming[]>([])
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [cameraOpen, setCameraOpen] = useState(false)
  const camera = useRef<HTMLInputElement>(null)
  const library = useRef<HTMLInputElement>(null)

  const refresh = () => qc.invalidateQueries({ queryKey: KEY })
  const setPlant = useSetPlant()

  // The camera stays open for one photo after another; without it (no permission yet, an older Android app), the
  // phone's own camera takes one at a time.
  const openCamera = () => (canUseCamera ? setCameraOpen(true) : camera.current?.click())

  const floating = useAddHere('Plant', openCamera)

  const addPhotos = async (files: FileList | File[] | null) => {
    const photos = Array.from(files ?? []).filter((f) => f.type.startsWith('image/') || /\.(heic|heif)$/i.test(f.name))
    if (!photos.length) return
    const queued = photos.map((f) => ({ id: newId(), url: URL.createObjectURL(f), file: f }))
    setNaming((n) => [...n, ...queued])
    const added: Plant[] = []
    const skipped: string[] = []
    // One at a time, so a kind photographed twice is noticed and only kept once.
    for (const q of queued) {
      try {
        const { plant, duplicate } = await api.addPlant(q.file)
        if (duplicate) skipped.push(plant.name)
        else added.push(plant)
        await refresh()
      } catch (e) {
        toast.error('Couldn’t add a photo', { description: (e as Error).message })
      } finally {
        setNaming((n) => n.filter((x) => x.id !== q.id))
        URL.revokeObjectURL(q.url)
      }
    }
    if (added.length) tap()
    const unclear = added.find((p) => p.name === 'New plant' || p.unsure)
    if (unclear) setOpenId(unclear.id)
    if (skipped.length) {
      const names = [...new Set(skipped)]
      const already = names.length === 1 ? `the ${names[0]}` : `${names.length} of these`
      toast(
        `${added.length ? `Added ${added.length === 1 ? 'one plant' : `${added.length} plants`}. ` : ''}You already have ${already}, so ${skipped.length === 1 ? 'that photo was' : 'those photos were'} left out.`,
      )
    }
  }

  const list = plants.data ?? []
  const total = list.length
  const toCheck = list.filter(due)
  const empty = plants.data && !list.length && !naming.length

  const addButtons = (
    <div className="flex flex-wrap justify-center gap-2">
      <button onClick={openCamera} className="btn-primary">
        <CameraIcon size={15} /> Take a photo
      </button>
      <button
        onClick={() => library.current?.click()}
        className="press inline-flex items-center gap-1.5 rounded-full bg-raised px-4 py-2 text-sm font-medium text-ink hover:bg-line/60"
      >
        <ImagePlus size={15} /> Choose photos
      </button>
    </div>
  )

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-bg">
      {cameraOpen && (
        <Camera
          onDone={(files) => {
            setCameraOpen(false)
            void addPhotos(files)
          }}
          onUnavailable={() => {
            setCameraOpen(false)
            camera.current?.click()
          }}
        />
      )}
      <input
        ref={camera}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        onChange={(e) => (addPhotos(e.target.files), (e.target.value = ''))}
      />
      <input
        ref={library}
        type="file"
        accept="image/*,.heic,.heif"
        multiple
        hidden
        onChange={(e) => (addPhotos(e.target.files), (e.target.value = ''))}
      />

      <PageHeader
        title="Plants"
        icon={Leaf}
        ground="bg"
        hairline={hairline}
        actions={
          <>
            {list.length > 0 && (
              <>
                {!floating && (
                  <HeaderButton icon={CameraIcon} label="Take a photo" compact aria-label="Take a photo of a plant" onClick={openCamera} />
                )}
                <HeaderButton
                  icon={ImagePlus}
                  label="Choose photos"
                  compact
                  aria-label="Add plants from photos"
                  onClick={() => library.current?.click()}
                />
              </>
            )}
            <HeaderButton icon={KeyRound} onClick={() => setSettingsOpen(true)} title="Plant name and care sources" />
          </>
        }
      />

      <div className="min-h-0 flex-1 overflow-y-auto" onScroll={onScroll}>
        <div className="mx-auto w-full max-w-2xl px-4 pt-2 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pt-6 md:pb-8">
          {list.length > 0 && (
            <p className="mb-4 animate-enter text-sm text-muted">
              {total === 1 ? 'One plant' : `${total} plants`}
              {toCheck.length > 0 &&
                ` · ${toCheck.length === 1 ? `the ${toCheck[0].name} to check today` : `${toCheck.length} to check today`}`}
            </p>
          )}

          <Loading query={plants} what="your plants" />

          {empty && (
            <EmptyState scene="sill" title="No plants yet" action={addButtons}>
              Take a photo of each plant, one after another. Harbour names them, looks up how to care for each and reminds you to water
              them.
            </EmptyState>
          )}

          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {list.map((p, n) => (
              <PlantCard
                key={p.id}
                plant={p}
                delay={n * 40}
                open={openId === p.id}
                onToggle={() => setOpenId((o) => (o === p.id ? null : p.id))}
                onChange={setPlant}
                onRemoved={() => {
                  setOpenId(null)
                  refresh()
                }}
              />
            ))}
            {naming.map((q) => (
              <li key={q.id} className="animate-enter overflow-hidden rounded-2xl bg-panel shadow-card">
                <img src={q.url} alt="" className="aspect-square w-full object-cover opacity-70" />
                <div className="px-3 pt-2.5 pb-3">
                  <span className="block h-3 w-24 animate-pulse rounded-full bg-raised" />
                  <p className="mt-1.5 truncate text-xs text-muted">Finding its name…</p>
                </div>
              </li>
            ))}
          </ul>

          {list.length > 0 && <p className="mt-8 text-center text-xs text-muted">Watering reminders are on the Plants list in Tasks.</p>}
        </div>
      </div>
      {settingsOpen && <Sources onDone={() => setSettingsOpen(false)} />}
    </main>
  )
}
