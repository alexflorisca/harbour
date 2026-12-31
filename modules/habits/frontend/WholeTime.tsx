import clsx from 'clsx'
import { format, parseISO } from 'date-fns'
import { plural } from '@/lib/format'
import type { Habit } from './api'
import { wholeTime } from './progress'

/** A habit since it was started, small under its week: a bar for each week or month, as high as it came near the aim. The one under way is darker. */
export function WholeTime({ habit: h, today }: { habit: Habit; today: string }) {
  const { by, stretches } = wholeTime(h, today)
  // In its first week, the days above are the whole of it.
  if (stretches.length < 2) return null
  const near = stretches.filter((s) => s.full >= 0.5).length
  return (
    <div
      role="img"
      aria-label={`${plural(stretches.length, by)} so far, ${near} at least halfway to the aim`}
      className={clsx('mt-4 flex h-8 items-end', stretches.length > 26 ? 'gap-px' : 'gap-[3px]')}
    >
      {stretches.map((s, i) => (
        <span
          key={s.from}
          title={`${by === 'week' ? `Week of ${format(parseISO(s.from), 'd MMM yyyy')}` : format(parseISO(s.from), 'MMMM yyyy')}: ${+s.done.toFixed(1)} of ${s.aim}`}
          className="flex h-full max-w-5 flex-1 items-end"
        >
          <span
            className={clsx(
              'min-h-[3px] w-full rounded-[2px] transition-[height] duration-500 ease-sheet',
              !s.done ? 'bg-line' : i === stretches.length - 1 ? 'bg-accent' : 'bg-accent/45',
            )}
            style={{ height: `${s.full * 100}%` }}
          />
        </span>
      ))}
    </div>
  )
}
