import { Command } from 'cmdk'
import { Clock, Sparkles } from 'lucide-react'
import { useEffect, useRef } from 'react'
import type { SearchPlace } from '../../module'
import { ItemGlyph } from '../../lib/format'
import { recentItems, recentSearches } from '../../lib/recent'
import { alongLine } from '../../lib/rows'

export function Recent({ onSearch, onOpen }: { onSearch: (q: string) => void; onOpen: (id: string) => void }) {
  const searches = recentSearches().slice(0, 4)
  const items = recentItems().slice(0, 6)
  return (
    <>
      {searches.length > 0 && (
        <Command.Group heading="Recent searches" className={groupClass}>
          {searches.map((s) => (
            <Command.Item key={s} value={`recent-q:${s}`} onSelect={() => onSearch(s)} className={rowClass}>
              <Clock size={15} className="text-faint" />
              {s}
            </Command.Item>
          ))}
        </Command.Group>
      )}
      {items.length > 0 && (
        <Command.Group heading="Recently opened" className={groupClass}>
          {items.map((i) => {
            return (
              <Command.Item key={i.id} value={`recent-item:${i.id}`} onSelect={() => onOpen(i.id)} className={rowClass}>
                <ItemGlyph item={i} size={15} className="text-faint" />
                <span className="truncate">{i.title || 'Untitled'}</span>
              </Command.Item>
            )
          })}
        </Command.Group>
      )}
    </>
  )
}

export function AskRow({ question, onSelect }: { question: string; onSelect: () => void }) {
  return (
    <Command.Item value={`ask:${question}`} onSelect={onSelect} className={rowClass}>
      <Sparkles size={15} className="text-accent" />
      <span className="truncate">
        Ask Harbour: <span className="text-muted">{question}</span>
      </span>
    </Command.Item>
  )
}

export function MeaningBadge() {
  return (
    <span
      title="Matched by meaning, not exact words"
      className="flex shrink-0 items-center gap-0.5 rounded bg-accent-soft px-1 text-[0.625rem] text-accent"
    >
      <Sparkles size={9} /> related
    </span>
  )
}

const TIPS: [string, string][] = [
  ['tag:bills', 'with a tag, or #bills'],
  ['in:finance', 'in a notebook'],
  ['type:pdf', 'note, pdf, image, audio'],
  ['after:2024-06', 'or before:2025'],
  ['is:pinned', 'pinned items'],
  ['-word', 'leave a word out'],
]

export function SearchTips() {
  return (
    <div className="px-3 pt-4 pb-2 text-left">
      <p className="group-label">Search tips</p>
      <div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1.5 text-xs text-muted">
        {TIPS.map(([code, label]) => (
          <span key={code}>
            <code className="rounded bg-raised px-1 py-0.5 text-2xs text-ink">{code}</code> {label}
          </span>
        ))}
      </div>
      <p className="mt-3 text-xs text-faint">Typos are fine. Results include things related in meaning, not only exact words.</p>
    </div>
  )
}

/** Narrows the search to one kind of thing. They keep their order while typing, with the page's own first. */
export function Pills({ places, only, onPick }: { places: SearchPlace[]; only: string | null; onPick: (id: string | null) => void }) {
  const line = useRef<HTMLDivElement>(null)
  // The keyboard can choose one that's out of sight.
  useEffect(() => {
    // Not returned: newer browsers give a promise, which isn't a clean-up.
    line.current?.querySelector('[aria-pressed="true"]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [only])
  return (
    <div
      ref={line}
      role="group"
      aria-label="What to search"
      onKeyDown={alongLine}
      className="fade-ends flex shrink-0 [scrollbar-width:none] gap-1.5 overflow-x-auto px-4 pt-1.5 pb-1 md:pt-2.5"
    >
      {[{ id: null, label: 'Everything' }, ...places].map((p) => (
        <button
          key={p.id}
          type="button"
          aria-pressed={only === p.id}
          // The keyboard stays up, with the words typed searched again.
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => onPick(p.id)}
          className="pill-filter"
        >
          {p.label}
        </button>
      ))}
    </div>
  )
}

/** A place's name over its results, with the way to the rest of them. */
export function PlaceHeading({
  label,
  more,
  onMore,
}: {
  label: string
  more: { label: string; to: string } | null
  onMore: (to: string) => void
}) {
  return (
    <span className="flex items-baseline justify-between gap-3">
      <span className="truncate">{label}</span>
      {more && (
        <button
          type="button"
          onClick={() => onMore(more.to)}
          className="tap relative shrink-0 text-[0.8125rem] font-medium tracking-normal text-accent normal-case hover:underline md:text-xs"
        >
          {more.label}
        </button>
      )}
    </span>
  )
}

export const groupClass =
  '[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:pt-2 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:text-2xs [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-faint [&_[cmdk-group-heading]]:uppercase'

export const rowClass = 'flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2.5 text-[0.9375rem] md:py-2 md:text-sm'
