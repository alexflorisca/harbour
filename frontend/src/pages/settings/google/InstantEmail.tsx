import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, Zap } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type GmailPush } from '../../../api'
import { ask } from '../../../lib/ask'
import { showError } from '../../../lib/showError'
import { CodeCopy, Field } from '../parts'
import { Problem } from './Problem'

const GUIDE = 'https://github.com/alexflorisca/harbour/blob/main/docs/google.md#instant-email'
const SCRIPT = 'https://raw.githubusercontent.com/alexflorisca/harbour/main/backend/scripts/instant-email.sh'
const SHELL = 'https://shell.cloud.google.com/?show=terminal'

const KEY = ['google', 'push']

/** Has Gmail tell Harbour when an email arrives, instead of Harbour asking. */
export function InstantEmail() {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const push = useQuery({
    queryKey: KEY,
    queryFn: api.gmailPush,
    // Google can take a few minutes to let a new key in.
    refetchInterval: (q) => (q.state.data?.on && !q.state.data.working ? 5000 : false),
  })
  const stop = useMutation({ mutationFn: api.gmailPushStop, onSuccess: (now) => qc.setQueryData(KEY, now), onError: showError })
  const p = push.data
  if (!p?.can_set_up || (!p.on && !p.project)) return null

  return (
    <div className="space-y-3 border-t border-line/70 pt-4">
      <div className="flex items-start gap-3">
        <Zap size={16} className="mt-0.5 shrink-0 text-accent" />
        <div className="min-w-0 flex-1 text-sm">
          <p className="font-medium">Instant email</p>
          <p className="text-muted">
            {!p.on
              ? 'Gmail can tell Harbour the moment an email arrives. Until then Harbour asks every few seconds while Email is open.'
              : p.working
                ? 'On. Gmail tells Harbour when an email arrives.'
                : 'Waiting for the first word from Google, which can take a few minutes. Harbour asks every few seconds meanwhile.'}
          </p>
        </div>
        {p.on ? (
          <button
            disabled={stop.isPending}
            onClick={async () =>
              (await ask({ title: 'Turn off instant email?', body: 'Harbour goes back to asking Gmail every few seconds while Email is open.', action: 'Turn off' })) &&
              stop.mutate()
            }
            className="btn-outline btn-small shrink-0"
          >
            Turn off
          </button>
        ) : (
          <button onClick={() => setOpen((o) => !o)} aria-expanded={open} className="btn-outline btn-small shrink-0">
            {open ? 'Close' : 'Set up'}
          </button>
        )}
      </div>
      {p.on && p.error && (
        <Problem>
          <span className="min-w-0 flex-1 break-words">Google isn’t letting Harbour know. It says: {p.error}</span>
        </Problem>
      )}
      {!p.on && open && <Steps project={p.project!} onDone={(now) => (qc.setQueryData(KEY, now), setOpen(false))} />}
    </div>
  )
}

function Steps({ project, onDone }: { project: string; onDone: (now: GmailPush) => void }) {
  const [key, setKey] = useState('')
  const save = useMutation({
    mutationFn: () => api.gmailPushSetUp(key),
    onSuccess: (now) => {
      toast.success('Instant email is on')
      onDone(now)
    },
    onError: showError,
  })
  return (
    <form
      className="space-y-3 text-sm text-muted"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate()
      }}
    >
      <p>
        It takes a few minutes, once.{' '}
        <a href={GUIDE} target="_blank" rel="noreferrer" className="text-accent hover:underline">
          What this sets up
        </a>
      </p>
      <ol className="list-decimal space-y-2 pl-5">
        <li>
          Open{' '}
          <a href={SHELL} target="_blank" rel="noreferrer" className="text-accent hover:underline">
            Google’s Cloud Shell
          </a>
          , a terminal in your browser, with the Google account that made Harbour’s Google project.
        </li>
        <li>
          Paste this command and press Enter. If Google asks, choose <b className="text-ink">Authorise</b>.
          <div className="mt-1.5">
            <CodeCopy block text={`curl -fsSL ${SCRIPT} | bash -s ${project}`} />
          </div>
        </li>
        <li>Copy the key it prints, all of it, and paste it here.</li>
      </ol>
      <Field label="Key">
        <textarea
          className="field h-20 resize-none font-mono text-xs"
          value={key}
          onChange={(e) => setKey(e.target.value)}
          aria-label="Key"
          autoComplete="off"
          spellCheck={false}
        />
      </Field>
      <button disabled={!key.trim() || save.isPending} className="btn-primary flex">
        {save.isPending && <Loader2 size={15} className="animate-spin" />} Turn on
      </button>
    </form>
  )
}
