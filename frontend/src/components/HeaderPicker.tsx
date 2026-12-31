import { ChevronDown } from 'lucide-react'
import Choose from './Choose'

/**
 * A small drop-down beside a page's title that narrows what the whole page shows (Email's accounts). It names the
 * current choice; tapping it opens a menu of the others. Pass it to `PageHeader` as `beside`.
 */
export default function HeaderPicker<K extends string>({
  options,
  current,
  label,
  onPick,
}: {
  options: { key: K; label: string }[]
  current: K
  /** What is being chosen, for screen readers. */
  label: string
  onPick: (key: K) => void
}) {
  return (
    <Choose
      label={label}
      value={current}
      options={options.map((o) => ({ value: o.key, label: o.label }))}
      onChange={onPick}
      className="press flex h-8 max-w-full min-w-0 items-center gap-1 rounded-full bg-raised pr-2 pl-3 text-sm font-medium text-muted transition hover:text-ink aria-expanded:text-ink"
    >
      <span className="truncate">{options.find((o) => o.key === current)?.label}</span>
      <ChevronDown size={14} className="shrink-0" />
    </Choose>
  )
}
