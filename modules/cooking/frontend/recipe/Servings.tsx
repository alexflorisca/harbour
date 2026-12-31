import clsx from 'clsx'
import { Minus, Plus } from 'lucide-react'
import { plural } from '@/lib/format'
import { IconButton } from './parts'

// Steps for a recipe that doesn't say how many it serves.
const MULTIPLES = [0.5, 1, 1.5, 2, 3, 4]

/** Changes how much the recipe makes: by servings when it says how many it serves, else by multiples. */
export function Servings({ base, scale, onChange }: { base: number | null; scale: number; onChange: (scale: number) => void }) {
  const servings = base ? Math.max(1, Math.round(base * scale)) : 0
  const at = MULTIPLES.indexOf(scale)
  const step = (delta: number) => {
    if (base) onChange(Math.max(1, servings + delta) / base)
    else onChange(MULTIPLES[Math.min(MULTIPLES.length - 1, Math.max(0, (at < 0 ? 1 : at) + delta))])
  }
  return (
    <div className="ml-auto flex items-center gap-0.5 rounded-full bg-raised text-[0.8em]">
      <IconButton label="Make less" onClick={() => step(-1)} disabled={base ? servings <= 1 : at === 0}>
        <Minus size={16} />
      </IconButton>
      <button
        onClick={() => onChange(1)}
        title={scale === 1 ? undefined : 'Back to the recipe as written'}
        className={clsx('min-w-[4.5em] text-center font-semibold tabular-nums', scale !== 1 && 'text-accent')}
      >
        <span key={scale} className="inline-block animate-tick">
          {base ? plural(servings, 'serving') : `×${scale}`}
        </span>
      </button>
      <IconButton label="Make more" onClick={() => step(1)} disabled={!base && at === MULTIPLES.length - 1}>
        <Plus size={16} />
      </IconButton>
    </div>
  )
}
