// What else in the library relates to a note: links to it, earlier notes like it, where its title comes up.

import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Sparkles, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type Item, type ListItem } from '../../api'
import { itemIcon } from '../../lib/format'
import { openInside } from '../../lib/openLink'

// Each check runs the model and reads the whole search index, so it waits for a real pause in the writing rather
// than every save.
const WRITTEN_BEFORE_PAUSE_MS = 8000

export function Backlinks({ links }: { links: Item['backlinks'] }) {
  return (
    <section className="mt-12 border-t border-line pt-5">
      <h2 className="mb-2 group-label">Linked from</h2>
      <div className="flex flex-wrap gap-1.5">
        {links.map((l) => {
          const Icon = itemIcon(l)
          return (
            <button
              key={l.id}
              onClick={() => openInside(`/?item=${l.id}`, true)}
              className="flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-sm hover:border-accent/40 hover:bg-bg"
            >
              <Icon size={13} className="text-faint" />
              {l.title || 'Untitled'}
            </button>
          )
        })}
      </div>
    </section>
  )
}

/** Opens a related item over the note: an email as the Email section shows it. */
const open = (i: ListItem) => (i.email && openInside(i.email.link)) || openInside(`/?item=${i.id}`, true)

function useConnections(id: string) {
  return useQuery({ queryKey: ['item', id, 'connections'], queryFn: () => api.connections(id), staleTime: 60_000 })
}

/** Earlier items on the same subject, rechecked once editing pauses. */
export function WrittenBefore({ item }: { item: Item }) {
  const [version, setVersion] = useState(item.updated_at)
  const [closed, setClosed] = useState(false)
  useEffect(() => {
    const t = setTimeout(() => setVersion(item.updated_at), WRITTEN_BEFORE_PAUSE_MS)
    return () => clearTimeout(t)
  }, [item.updated_at])
  const found = useQuery({
    queryKey: ['written-before', item.id, version],
    queryFn: () => api.writtenBefore(item.id),
    enabled: !closed && !!item.title,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  })
  if (closed || !item.title || !found.data?.length) return null
  return (
    <section className="mt-12 border-t border-line pt-5">
      <h2 className="mb-2 flex items-center gap-1.5 group-label">
        <Sparkles size={12} className="text-accent" /> Related
        <button onClick={() => setClosed(true)} className="tap ml-auto rounded-lg p-0.5 hover:text-ink" aria-label="Hide">
          <X size={13} />
        </button>
      </h2>
      <ul className="space-y-0.5">
        {found.data.map((i) => {
          const Icon = itemIcon(i)
          return (
            <li key={i.id}>
              <button
                onClick={() => open(i)}
                className="flex w-full items-center gap-2 rounded-lg py-1 text-left text-sm hover:text-accent"
              >
                <Icon size={13} className="shrink-0 text-faint" />
                <span className="truncate">{i.title || 'Untitled'}</span>
              </button>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export function MentionedIn({ id }: { id: string }) {
  const mentions = useConnections(id).data?.mentioned_in
  if (!mentions?.length) return null
  return (
    <section className="mt-8">
      <h2 className="mb-2 group-label">Mentioned in</h2>
      <div className="flex flex-wrap gap-1.5">
        {mentions.map((m) => {
          const Icon = itemIcon(m)
          return (
            <button
              key={m.id}
              onClick={() => open(m)}
              className="flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1.5 text-sm hover:border-accent/40 hover:bg-bg"
            >
              <Icon size={13} className="text-faint" />
              {m.title || 'Untitled'}
            </button>
          )
        })}
      </div>
    </section>
  )
}
