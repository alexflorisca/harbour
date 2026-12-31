import { Clock, ExternalLink, Flame, Timer, Users } from 'lucide-react'
import type { ReactNode } from 'react'
import type { RecipeDoc } from '../recipe'

const FACT_ICONS: Record<string, ReactNode> = {
  serves: <Users size={15} />,
  makes: <Users size={15} />,
  prep: <Timer size={15} />,
  cook: <Flame size={15} />,
  total: <Clock size={15} />,
}

/** Serves, times and so on, on one line while cooking. */
export function FactsLine({ facts }: { facts: RecipeDoc['facts'] }) {
  return (
    <p className="text-[0.75em] text-muted">
      {facts.map((f, i) => (
        <span key={f.label}>
          {i > 0 && ' · '}
          {f.label} <strong className="font-semibold text-ink">{f.value}</strong>
        </span>
      ))}
    </p>
  )
}

export function FactChips({ facts }: { facts: RecipeDoc['facts'] }) {
  return (
    <div className="mt-3 flex flex-wrap gap-2">
      {facts.map((f) => (
        <span key={f.label} className="flex items-center gap-1.5 rounded-full bg-raised px-3 py-1.5 text-[0.8em]">
          <span className="text-faint">{FACT_ICONS[f.label.toLowerCase()]}</span>
          <span className="text-muted">{f.label}</span>
          <span className="font-semibold">{f.value}</span>
        </span>
      ))}
    </div>
  )
}

export function SourceLink({ source }: { source: NonNullable<RecipeDoc['source']> }) {
  return (
    <a
      href={source.href || undefined}
      target="_blank"
      rel="noreferrer"
      className="mt-8 inline-flex items-center gap-1.5 text-[0.8em] text-faint hover:text-ink"
    >
      <ExternalLink size={13} /> {source.label}
      {source.by && ` · ${source.by}`}
    </a>
  )
}
