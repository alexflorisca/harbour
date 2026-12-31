import clsx from 'clsx'
import { format, parseISO } from 'date-fns'
import { Check, Droplet, Gauge, Leaf, PawPrint, Sun } from 'lucide-react'
import { type ReactNode } from 'react'
import { toast } from 'sonner'
import { PlaceholderRows } from '@/components/Placeholder'
import SheetHeader from '@/components/SheetHeader'
import Sheet from '@/components/Sheet'
import Stepper from '@/components/Stepper'
import { ask } from '@/lib/ask'
import { api, type Plant } from './api'
import { checkLabel, due } from './check'
import { PlantDrawing } from './drawing/PlantDrawing'
import { NameFix, Rename } from './names'
import { row } from '@/lib/rows'

export function PlantCard({
  plant: p,
  delay,
  open,
  onToggle,
  onChange,
  onRemoved,
}: {
  plant: Plant
  delay: number
  open: boolean
  onToggle: () => void
  onChange: (p: Plant) => void
  onRemoved: () => void
}) {
  const unnamed = p.name === 'New plant'
  const check = checkLabel(p.next_check)
  const isDue = due(p)

  const watered = () => markWatered(p, onChange)
  const name = nameOf(p)
  return (
    <li
      style={{ animationDelay: `${delay}ms` }}
      className="group relative animate-enter overflow-hidden rounded-2xl bg-panel shadow-card transition-shadow hover:shadow-lift"
    >
      <button {...row()} onClick={onToggle} aria-haspopup="dialog" className="press row-card block w-full rounded-2xl text-left">
        <Picture plant={p} className="aspect-square w-full" />
        <span className="block px-3 pt-2.5 pb-3">
          <span className={clsx('block truncate text-sm font-medium', unnamed && 'text-muted')}>{name}</span>
          {check ? (
            <span className={clsx('mt-0.5 flex items-center gap-1 text-xs', isDue ? 'font-medium text-accent' : 'text-muted')}>
              <Droplet size={11} className={isDue ? 'fill-current' : ''} /> {check}
            </span>
          ) : (
            <span className="mt-0.5 block truncate text-xs text-muted">
              {unnamed ? 'Tap to name it' : p.care ? p.scientific : 'Looking up its care…'}
            </span>
          )}
        </span>
      </button>
      {isDue && (
        <button
          onClick={watered}
          aria-label={`${p.name}: watered today`}
          title="Watered today"
          className="press tap absolute top-2 right-2 grid size-10 place-items-center rounded-full bg-panel/90 text-accent shadow-lift backdrop-blur"
        >
          <Droplet size={18} />
        </button>
      )}

      {open && <PlantSheet plant={p} onClose={onToggle} onChange={onChange} onRemoved={onRemoved} />}
    </li>
  )
}

const nameOf = (p: Plant) => (p.name === 'New plant' ? 'What is this?' : p.name)

async function markWatered(p: Plant, onChange: (p: Plant) => void) {
  try {
    onChange(await api.watered(p.id))
  } catch (e) {
    toast.error('Not saved', { description: (e as Error).message })
  }
}

/** A plant opened: how to care for it and when it was last watered, with its name and reminder to change. */
export function PlantSheet({
  plant: p,
  onClose,
  onChange,
  onRemoved,
}: {
  plant: Plant
  onClose: () => void
  onChange: (p: Plant) => void
  onRemoved: () => void
}) {
  const unnamed = p.name === 'New plant'
  const isDue = due(p)
  const name = nameOf(p)

  const save = async (changes: Parameters<typeof api.updatePlant>[1]) => {
    try {
      onChange(await api.updatePlant(p.id, changes))
    } catch (e) {
      toast.error('Not saved', { description: (e as Error).message })
    }
  }

  const remove = async () => {
    const yes = await ask({
      title: `Remove the ${p.name}?`,
      body: 'Its card and watering reminder go. Add it again any time with a photo.',
      action: 'Remove',
      danger: true,
    })
    if (!yes) return
    try {
      await api.removePlant(p.id)
      onRemoved()
    } catch (e) {
      toast.error('Couldn’t remove it', { description: (e as Error).message })
    }
  }

  const watered = () => markWatered(p, onChange)

  return (
    <Sheet label={name} onClose={onClose} bare>
      <div className="overflow-y-auto rounded-t-2xl">
        <SheetHeader
          before={<Picture plant={p} photo={p.unsure} className="size-24 shrink-0 rounded-2xl" />}
          title={name}
          detail={
            <>
              {p.scientific && <p className="italic">{p.scientific}</p>}
              {p.last_watered && <p className="mt-1 text-xs">Last watered {format(parseISO(p.last_watered), 'd MMM')}</p>}
            </>
          }
          onClose={onClose}
          className="px-5 pt-1 pb-4 md:pt-5"
        />
        <div className="space-y-4 px-5 pb-5">
          {(unnamed || p.unsure) && <NameFix plant={p} onSave={save} />}

          {p.care ? <CareNotes care={p.care} /> : !unnamed && <PlaceholderRows rows={2} lines={1} />}
          {p.care && (
            <div className="flex flex-wrap items-center gap-3">
              <button
                onClick={watered}
                className={clsx(
                  'press inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-sm font-medium',
                  isDue ? 'btn-accent bg-accent text-white' : 'bg-raised text-ink hover:bg-line/60',
                )}
              >
                <Check size={15} /> Watered today
              </button>
              <CheckEvery days={p.water_days ?? 7} onChange={(water_days) => save({ water_days })} />
            </div>
          )}

          <div className="-ml-3 flex flex-wrap gap-2 pt-1">
            {!unnamed && !p.unsure && <Rename plant={p} onSave={save} />}
            <button onClick={remove} className="btn-text btn-small">
              Remove
            </button>
          </div>
        </div>
      </div>
    </Sheet>
  )
}

/** A drawing of its kind; the photo it was added from only until it has a name, or where `photo` asks for it. */
export function Picture({ plant: p, photo, className }: { plant: Plant; photo?: boolean; className: string }) {
  if (p.photo && (photo || !p.look))
    return <img src={p.photo} alt="" loading="lazy" className={clsx('bg-raised object-cover', className)} />
  return p.look ? (
    <span className={clsx('block overflow-hidden', className)}>
      <PlantDrawing name={p.name} look={p.look} />
    </span>
  ) : (
    <span className={clsx('grid place-items-center bg-accent-soft text-accent', className)}>
      <Leaf size={26} />
    </span>
  )
}

const EFFORT: Record<string, string> = { Low: 'Easy going', High: 'Needs attention' }

const CARE_FROM: Record<string, string> = {
  perenual: 'Care from Perenual’s plant database.',
  claude: 'Care written by AI.',
}

/** How to look after a plant, and where that came from. */
function CareNotes({ care }: { care: NonNullable<Plant['care']> }) {
  return (
    <>
      {care.summary && <p className="text-sm text-ink">{care.summary}</p>}
      <dl className="space-y-2.5 text-sm">
        <CareRow icon={<Droplet size={15} />} label="Water">
          {care.water}
        </CareRow>
        {care.light && (
          <CareRow icon={<Sun size={15} />} label="Light">
            {care.light}
          </CareRow>
        )}
        {care.level && (
          <CareRow icon={<Gauge size={15} />} label="Care">
            {EFFORT[care.level] ?? 'Some attention'}
          </CareRow>
        )}
        {care.pets && (
          <CareRow icon={<PawPrint size={15} />} label="Pets">
            {care.pets}
          </CareRow>
        )}
      </dl>
      {care.tips.length > 0 && (
        <ul className="space-y-1 text-sm text-muted">
          {care.tips.map((t) => (
            <li key={t} className="flex gap-2">
              <span className="mt-2 size-1 shrink-0 rounded-full bg-faint" />
              {t}
            </li>
          ))}
        </ul>
      )}
      <p className="text-xs text-faint">
        {CARE_FROM[care.source] ??
          'A plain houseplant routine. Add a Perenual key (the key at the top of Plants) for care made for this plant.'}
      </p>
    </>
  )
}

/** How many days apart to check the soil. */
function CheckEvery({ days, onChange }: { days: number; onChange: (days: number) => void }) {
  return (
    <span className="flex items-center gap-1.5 text-xs text-muted">
      Check every
      <Stepper of="days" least={days <= 1} most={days >= 60} onStep={(by) => onChange(days + by)}>
        <span key={days} className="w-5 animate-fade text-center text-sm font-medium text-ink tabular-nums">
          {days}
        </span>
      </Stepper>
      days
    </span>
  )
}

function CareRow({ icon, label, children }: { icon: ReactNode; label: string; children: ReactNode }) {
  return (
    <div className="flex gap-3">
      <dt className="flex w-16 shrink-0 items-center gap-1.5 text-muted">
        <span className="text-accent">{icon}</span>
        {label}
      </dt>
      <dd className="min-w-0 flex-1 text-ink">{children}</dd>
    </div>
  )
}
