import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Sparkles, X } from 'lucide-react'
import { api, type Item } from '../../api'
import { showError } from '../../lib/showError'

/** The few tags Harbour gave a note itself, beside the person's own. Taking one off keeps it off. */
export function AutoTags({ item, onOpen }: { item: Item; onOpen: (name: string) => void }) {
  const qc = useQueryClient()
  const takeOff = useMutation({
    mutationFn: (name: string) => api.takeOffAutoTag(item.id, name),
    onMutate: (name) => qc.setQueryData<Item>(['item', item.id], (i) => i && { ...i, auto_tags: i.auto_tags?.filter((t) => t !== name) }),
    onError: showError,
    onSettled: () => {
      for (const key of [['item', item.id], ['tags'], ['items']]) qc.invalidateQueries({ queryKey: key })
    },
  })
  return item.auto_tags?.map((t) => (
    <span
      key={t}
      title="Added by Harbour"
      className="flex items-center rounded-lg bg-raised py-1.5 pr-1 pl-2 text-sm text-muted md:py-0.5 md:pl-1.5 md:text-xs"
    >
      <Sparkles size={10} aria-label="Added by Harbour:" className="mr-1 text-accent" />
      <button onClick={() => onOpen(t)} className="hover:text-ink">
        {t}
      </button>
      <button
        onClick={() => takeOff.mutate(t)}
        className="tap ml-0.5 rounded-lg p-1 opacity-50 hover:opacity-100 md:p-0"
        aria-label={`Remove ${t}`}
      >
        <X size={12} />
      </button>
    </span>
  ))
}
