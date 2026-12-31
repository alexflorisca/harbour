import { useQuery } from '@tanstack/react-query'
import { Book } from 'lucide-react'
import { api } from '../api'
import Choose from './Choose'

export default function NotebookSelect({ value, onChange }: { value: string | null; onChange: (id: string | null) => void }) {
  const notebooks = useQuery({ queryKey: ['notebooks'], queryFn: api.notebooks })
  const options = [{ value: '', label: 'No notebook' }, ...(notebooks.data ?? []).map((n) => ({ value: n.id, label: n.name }))]
  return (
    <Choose
      label="Notebook"
      value={value ?? ''}
      options={options}
      onChange={(id) => onChange(id || null)}
      className="flex max-w-full items-center gap-1.5 rounded-lg bg-raised px-2.5 py-1.5 text-sm text-muted transition hover:text-ink md:px-2 md:py-0.5 md:text-xs"
    >
      <Book size={12} className="shrink-0" />
      <span className="truncate">{options.find((o) => o.value === (value ?? ''))?.label ?? 'Notebook'}</span>
    </Choose>
  )
}
