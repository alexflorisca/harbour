import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BookmarkCheck, BookmarkPlus } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../../api'
import { showError } from '../../lib/showError'

/** Keeps a search in the sidebar. */
export default function SaveSearch({ query, name }: { query: string; name: string }) {
  const qc = useQueryClient()
  const saved = useQuery({ queryKey: ['searches'], queryFn: api.searches })
  const save = useMutation({
    mutationFn: () => api.saveSearch(name.slice(0, 100), query),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['searches'] })
      toast.success('Search saved', { description: 'It’s in the sidebar.' })
    },
    onError: showError,
  })
  if (saved.data?.some((s) => s.query === query.trim()))
    return (
      <span className="ml-auto flex shrink-0 items-center gap-1 text-accent">
        <BookmarkCheck size={13} /> Saved
      </span>
    )
  return (
    <button
      onClick={() => save.mutate()}
      disabled={save.isPending}
      className="ml-auto flex shrink-0 items-center gap-1 rounded-full border border-line bg-panel px-2.5 py-1 font-medium text-ink hover:border-accent hover:text-accent"
    >
      <BookmarkPlus size={13} /> Save search
    </button>
  )
}
