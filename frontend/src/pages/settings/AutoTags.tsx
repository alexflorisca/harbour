// Settings → Connections → Automatic tags: whether Harbour tags notes itself, and the one list it tags from.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Tags, X } from 'lucide-react'
import { useState } from 'react'
import { api, type AutoTags } from '../../api'
import { plural } from '../../lib/format'
import { showError } from '../../lib/showError'
import { Card, Switch } from './parts'

const KEY = ['auto-tags']

export function AutoTagsCard() {
  const qc = useQueryClient()
  const { data } = useQuery({
    queryKey: KEY,
    queryFn: api.autoTags,
    // While it works through the notes, the count goes down as you watch.
    refetchInterval: (q) => (q.state.data?.on && (q.state.data.waiting > 0 || !q.state.data.tags.length) ? 10_000 : false),
  })
  const [name, setName] = useState('')
  const change = useMutation({
    mutationFn: (run: () => Promise<AutoTags>) => run(),
    onSuccess: (now) => {
      qc.setQueryData(KEY, now)
      for (const key of ['tags', 'item', 'items']) qc.invalidateQueries({ queryKey: [key] })
    },
    onError: showError,
  })
  if (!data) return null

  return (
    <Card
      icon={<Tags size={18} />}
      title="Automatic tags"
      description="Your AI reads each note and gives it a tag or two from the list below, only when it’s sure. Your own tags stay as they are. Notes that look like they hold passwords, bank details or identity documents are skipped unless the AI runs on this computer, though some can be missed."
    >
      <div className="flex items-center justify-between gap-3 text-sm">
        <span>
          Tag my notes
          <span className="block text-xs text-faint">{progress(data)}</span>
        </span>
        <Switch
          label="Tag my notes"
          on={data.on}
          disabled={change.isPending || (!data.available && !data.on)}
          onChange={(on) => change.mutate(() => api.setAutoTags(on))}
        />
      </div>
      {(data.on || data.tags.length > 0) && (
        <>
          <ul className="flex flex-wrap gap-1.5">
            {data.tags.map((t) => (
              <li
                key={t.id}
                title={t.scope || undefined}
                className="flex items-center gap-1 rounded-lg bg-raised py-1.5 pr-1 pl-2 text-sm text-muted md:py-0.5 md:text-xs"
              >
                {t.name}
                <span className="text-faint">{t.count}</span>
                <button
                  onClick={() => change.mutate(() => api.removeAutoTag(t.id))}
                  className="tap rounded-lg p-1 opacity-80 hover:opacity-100 md:p-0.5"
                  aria-label={`Remove ${t.name} from the list`}
                >
                  <X size={12} />
                </button>
              </li>
            ))}
          </ul>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              if (name.trim()) change.mutate(() => api.addAutoTag(name.trim()), { onSuccess: () => setName('') })
            }}
          >
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={60}
              enterKeyHint="done"
              placeholder="Add a subject, then Enter"
              aria-label="Add a subject to the list"
              className="field md:w-64"
            />
          </form>
        </>
      )}
    </Card>
  )
}

function progress({ on, available, tags, waiting }: AutoTags): string {
  if (!available) return 'Needs an AI, chosen above.'
  if (!on) return 'Uses some of your AI allowance to read every note once, then new ones as they arrive.'
  if (!tags.length) return 'Making the list from your notes…'
  return waiting ? `${plural(waiting, 'note')} still to read` : 'Up to date'
}
