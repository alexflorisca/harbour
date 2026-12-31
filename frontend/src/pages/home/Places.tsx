import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { Minus, Plus } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { api, type Capabilities, type HomeButtons } from '../../api'
import { row } from '../../lib/rows'
import { showError } from '../../lib/showError'
import { useSidebarLayout } from '../../lib/sidebar'
import { useEscape } from '../../lib/useKeydown'
import { useModules } from '../../modules'
import { chosen, homeButtons, type Place } from './buttons'
import { useArrange } from './useArrange'

const GRID = 'relative -mx-2 grid grid-cols-4 gap-y-6'
const TILE = 'flex min-w-0 flex-col items-center gap-2.5 text-[0.8125rem] text-muted'
const QUIET = 'press py-1.5 text-sm'

/** The ways on from Home, which people choose and put in order right here. */
export function Places() {
  const { links } = useModules()
  const layout = useSidebarLayout()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false }).data
  const now = homeButtons(links, caps, layout)
  const save = useSaveButtons()

  // Home stays ready under the other pages, so leaving it is what ends the editing.
  const { key } = useLocation()
  const [editingAt, setEditingAt] = useState<string | null>(null)
  const editing = editingAt === key
  useEscape(() => setEditingAt(null), editing)

  return (
    <nav aria-label="Places">
      {editing ? (
        <Editing now={now} saved={caps?.home_buttons} save={save} onDone={() => setEditingAt(null)} />
      ) : (
        <>
          <div className={GRID}>
            {now.shown.map((place) => (
              <Link key={place.id} {...row()} to={place.to} data-place={place.to} className={clsx(TILE, 'group press hover:text-ink')}>
                <Face place={place} />
              </Link>
            ))}
          </div>
          {/* Nothing to choose from until it's known what is on. */}
          {caps && (
            <button onClick={() => setEditingAt(key)} className={clsx(QUIET, 'mt-4 text-muted hover:text-ink')}>
              Edit buttons
            </button>
          )}
        </>
      )}
    </nav>
  )
}

function Face({ place: { icon: Icon, label }, off }: { place: Place; off?: boolean }) {
  return (
    <>
      <span
        className={clsx(
          'grid size-15 place-items-center rounded-[1.25rem] bg-panel text-accent shadow-card transition group-hover:shadow-lift',
          off && 'opacity-60 group-hover:opacity-100',
        )}
      >
        <Icon size={25} strokeWidth={1.75} />
      </span>
      <span className="max-w-full truncate">{label}</span>
    </>
  )
}

function Editing({
  now,
  saved,
  save,
  onDone,
}: {
  now: ReturnType<typeof homeButtons>
  saved: HomeButtons | null | undefined
  save: (buttons: HomeButtons) => void
  onDone: () => void
}) {
  const ids = now.shown.map((p) => p.id)
  const keep = (next: string[]) => save(chosen(next, now, saved))
  const { grid, order, dragging, handle } = useArrange(ids, keep)
  const done = useRef<HTMLButtonElement>(null)
  useEffect(() => done.current?.focus({ preventScroll: true }), [])

  const badge = 'absolute top-0 left-1/2 grid size-5.5 place-items-center rounded-full bg-panel shadow-card'
  return (
    <div className="space-y-6">
      <div>
        <div ref={grid} className={clsx(GRID, dragging && 'select-none')}>
          {order.map((id) => {
            const place = now.shown.find((p) => p.id === id)
            if (!place) return null
            return (
              <div key={id} data-button={id} className={clsx('relative', dragging === id && 'z-10')}>
                <button
                  {...handle(id)}
                  data-drags
                  aria-label={`Move ${place.label}. Use the arrow keys to move it.`}
                  className={clsx(TILE, 'w-full cursor-grab touch-none active:cursor-grabbing')}
                >
                  <Face place={place} />
                </button>
                <button
                  aria-label={`Take ${place.label} off Home`}
                  onClick={() => {
                    // It goes with its tile, so the focus goes where it's always safe.
                    done.current?.focus({ preventScroll: true })
                    keep(ids.filter((x) => x !== id))
                  }}
                  className={clsx(badge, 'press tap ml-4 -translate-y-1.5 text-muted hover:text-ink')}
                >
                  <Minus size={13} strokeWidth={2.5} />
                </button>
              </div>
            )
          })}
        </div>
        <div className="mt-4 flex items-center gap-5">
          <button ref={done} onClick={onDone} className={clsx(QUIET, 'font-medium text-accent')}>
            Done
          </button>
          {saved && (
            <button onClick={() => save({ shown: [], hidden: [] })} className={clsx(QUIET, 'text-muted hover:text-ink')}>
              Reset
            </button>
          )}
          <span className="ml-auto text-sm text-muted">Drag to reorder</span>
        </div>
      </div>
      {now.others.length > 0 && (
        <section aria-label="Not on Home">
          <h2 className="mb-4 text-sm text-muted">Not on Home</h2>
          <div className={GRID}>
            {now.others.map((place) => (
              <button
                key={place.id}
                aria-label={`Put ${place.label} on Home`}
                onClick={() => {
                  done.current?.focus({ preventScroll: true })
                  keep([...ids, place.id])
                }}
                className={clsx(TILE, 'group press relative hover:text-ink')}
              >
                <Face place={place} off />
                <span className={clsx(badge, 'ml-4 -translate-y-1.5 text-accent')}>
                  <Plus size={13} strokeWidth={2.5} />
                </span>
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}

/** Saves the buttons, shown at once and kept for every device. */
function useSaveButtons() {
  const qc = useQueryClient()
  const { mutate } = useMutation({
    mutationFn: api.setHomeButtons,
    // One after another, so the last choice is the one that stays.
    scope: { id: 'home-buttons' },
    onError: (e) => {
      void qc.invalidateQueries({ queryKey: ['capabilities'] })
      showError(e)
    },
  })
  return (buttons: HomeButtons) => {
    const usual = !buttons.shown.length && !buttons.hidden.length
    void qc.cancelQueries({ queryKey: ['capabilities'] })
    qc.setQueryData<Capabilities>(['capabilities'], (c) => c && { ...c, home_buttons: usual ? null : buttons })
    mutate(buttons)
  }
}
