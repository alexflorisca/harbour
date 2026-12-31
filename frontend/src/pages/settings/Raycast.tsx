// Settings: Harbour in Raycast, and the keys made for it.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Command } from 'lucide-react'
import { api } from '../../api'
import { ask } from '../../lib/ask'
import { ago } from '../../lib/format'
import { showError } from '../../lib/showError'
import { Card, CodeCopy, Field } from './parts'

const GUIDE = 'https://github.com/alexflorisca/harbour/tree/main/extension/raycast#readme'

export function Raycast() {
  const qc = useQueryClient()
  const keys = useQuery({ queryKey: ['app-keys'], queryFn: api.appKeys })
  const settled = { onSettled: () => qc.invalidateQueries({ queryKey: ['app-keys'] }), onError: showError }
  const make = useMutation({ mutationFn: () => api.makeAppKey('Raycast'), ...settled })
  const remove = useMutation({ mutationFn: api.removeAppKey, ...settled })
  if (!keys.data) return null
  // The one just made, whose key stays on show while older ones are removed.
  const newest = keys.data[0]?.id

  return (
    <Card
      icon={<Command size={18} />}
      title="Raycast"
      description="Add things, search, ask and see your day from Raycast, whatever app you’re in."
    >
      <p className="text-sm text-muted">
        <a href={GUIDE} target="_blank" rel="noreferrer" className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent">
          Install the extension
        </a>
        , then give it this address and a key. A key can read, add and tick off. It can’t delete anything, send email or change settings.
      </p>
      <Field label="Address">
        <CodeCopy block text={window.location.origin} />
      </Field>
      {make.data ? (
        <Field label="Key, shown only this once">
          <CodeCopy block text={make.data.key} />
        </Field>
      ) : (
        <button
          onClick={() => make.mutate()}
          disabled={make.isPending}
          className="press rounded-full bg-raised px-4 py-2 text-sm font-medium hover:bg-line disabled:opacity-50"
        >
          Make a key
        </button>
      )}
      {keys.data.length > 0 && (
        <ul className="divide-y divide-line text-sm">
          {keys.data.map((k) => (
            <li key={k.id} className="flex items-center gap-3 py-2">
              <span className="min-w-0 flex-1">
                <span className="block truncate">{k.name}</span>
                <span className="block text-xs text-faint">
                  Made {ago(k.created_at)}, {k.last_used ? `used ${ago(k.last_used)}` : 'not used yet'}
                </span>
              </span>
              <button
                disabled={remove.isPending}
                onClick={async () =>
                  (await ask({
                    title: 'Remove this key?',
                    body: 'Whatever uses it can no longer reach your Harbour. What it added stays.',
                    action: 'Remove',
                    danger: true,
                  })) && remove.mutate(k.id, { onSuccess: () => k.id === newest && make.reset() })
                }
                className="tap relative shrink-0 text-xs text-faint hover:text-danger"
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
