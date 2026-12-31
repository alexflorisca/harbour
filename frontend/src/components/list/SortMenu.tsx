import clsx from 'clsx'
import { ArrowDownUp } from 'lucide-react'
import Choose from '../Choose'
import type { Sort } from '../../lib/nav'

const SORTS: { value: Sort | ''; label: string }[] = [
  { value: '', label: 'Best match' },
  { value: 'updated', label: 'Last edited' },
  { value: 'created', label: 'Newest first' },
  { value: 'oldest', label: 'Oldest first' },
  { value: 'title', label: 'Title' },
]

/** What order the list is in. */
export default function SortMenu({
  sort,
  searching,
  onChange,
}: {
  sort: Sort | null
  searching: boolean
  onChange: (s: Sort | null) => void
}) {
  const options = searching ? SORTS : SORTS.filter((o) => o.value !== '')
  const current = sort ?? (searching ? '' : 'updated')
  const label = SORTS.find((o) => o.value === current)?.label
  return (
    <Choose
      label="Sort"
      heading
      title={`Sort: ${label}`}
      value={current}
      options={options}
      onChange={(to) => onChange(to === (searching ? '' : 'updated') ? null : to || null)}
      className={clsx(
        'press tap relative grid size-8 place-items-center rounded-full transition hover:bg-raised hover:text-ink',
        sort ? 'text-accent' : 'text-muted',
      )}
    >
      <ArrowDownUp className="size-5 md:size-4" />
    </Choose>
  )
}
