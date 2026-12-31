import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from 'sonner'
import { api } from '../api'
import { showError } from '../lib/showError'

/** Offers sample notes while the library is empty, so a new user can try search and organising straight away. */
export default function SampleNotes({ className }: { className?: string }) {
  const qc = useQueryClient()
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats })
  const [adding, setAdding] = useState(false)
  if (stats.data?.all !== 0) return null
  const add = async () => {
    setAdding(true)
    try {
      const { added } = await api.addSampleNotes()
      toast.success(`Added ${added} sample notes`)
      qc.invalidateQueries()
    } catch (e) {
      showError(e)
    } finally {
      setAdding(false)
    }
  }
  return (
    <button
      onClick={add}
      disabled={adding}
      className={`press rounded-full border border-line px-4 py-2 text-sm font-medium text-muted transition hover:text-ink disabled:opacity-50 ${className ?? ''}`}
    >
      Add sample notes
    </button>
  )
}
