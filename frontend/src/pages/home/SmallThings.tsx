import { useQueries, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import type { SmallThing, SmallThings as Source } from '../../module'
import { useModules } from '../../modules'
import { leaveRow, row } from '../../lib/rows'
import { showError } from '../../lib/showError'
import { sayTicked } from '../../lib/ticked'
import type { Done } from './day'

const MOST = 4

interface FromModule {
  source: Source
  toDo: SmallThing[]
  done: Done[]
}

/** The small things modules have for today, such as habits: what this part of the day is for, and what's done. */
export function useSmallThings(day: string, now: Date): { all: FromModule[]; loading: boolean } {
  const sources = useModules().modules.flatMap((m) => m.today ?? [])
  const found = useQueries({ queries: sources.map((s) => ({ queryKey: s.key(day), queryFn: () => s.load(day) })) })
  return {
    all: sources.flatMap((source, i) => {
      const data = found[i].data
      if (data === undefined) return []
      return { source, toDo: source.toDo(data, now), done: source.done(data, day).map(({ text }) => ({ text, to: source.to })) }
    }),
    loading: found.some((f) => f.isLoading),
  }
}

/** Ticked with a tap, and gone. A few, as they're a nudge and not the list. */
export function SmallThings({ source, things, day }: { source: Source; things: SmallThing[]; day: string }) {
  const qc = useQueryClient()
  const shown = things.length > MOST + 1 ? things.slice(0, MOST) : things
  const tick = async ({ id, text }: SmallThing) => {
    leaveRow()
    const saving = source.tick(qc, id, day, true)
    sayTicked(qc, { text, saving, undo: () => source.tick(qc, id, day, false), onUndo: () => {} })
    await saving.catch(showError)
  }
  return (
    <section aria-label={source.label} className="flex animate-enter flex-wrap items-center gap-2 [animation-delay:90ms]">
      {shown.map((t) => (
        <button
          key={t.id}
          {...row({ x: () => void tick(t) })}
          onClick={() => void tick(t)}
          aria-label={`Mark “${t.text}” done`}
          className="group press tap flex max-w-full items-center gap-2 rounded-full bg-panel py-2 pr-3.5 pl-2.5 text-[0.9375rem] shadow-card transition hover:shadow-lift"
        >
          <span className="size-4 shrink-0 rounded-full border-[1.5px] border-accent/50 transition group-hover:border-accent" />
          <span className="truncate">{t.text}</span>
        </button>
      ))}
      {shown.length < things.length && (
        <Link {...row()} to={source.to} className="px-2 py-2 text-sm text-muted hover:text-ink">
          {things.length - shown.length} more
        </Link>
      )}
    </section>
  )
}
