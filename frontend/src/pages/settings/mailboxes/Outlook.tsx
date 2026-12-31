// Signing in to Microsoft: setting it up once for this Harbour, then typing a code at Microsoft's page.
import { useMutation, useQuery } from '@tanstack/react-query'
import { ExternalLink, Loader2 } from 'lucide-react'
import { useEffect, useEffectEvent, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api, ApiError, type MailAccount, type OutlookSignIn } from '../../../api'
import { showError } from '../../../lib/showError'
import { CodeCopy, Field } from '../parts'

const ENTRA = 'https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade'

const AZURE = 'https://azure.microsoft.com/pricing/purchase-options/azure-account'

/** How to register Harbour with Microsoft, and where to paste what it gives. */
export function OutlookSetup({
  redirectUri,
  own,
  onSaved,
  onCancel,
}: {
  redirectUri: string
  own: boolean
  onSaved: () => void
  onCancel: () => void
}) {
  const [id, setId] = useState('')
  const [secret, setSecret] = useState('')
  const [withSecret, setWithSecret] = useState(false)
  const save = useMutation({
    mutationFn: () => api.outlookSetClient(id.trim(), withSecret ? secret.trim() : ''),
    onSuccess: () => {
      toast.success('Your registration is saved', { description: 'Accounts added from now on use it.' })
      onSaved()
    },
    onError: showError,
  })
  const drop = useMutation({
    mutationFn: api.outlookDropClient,
    onSuccess: () => {
      toast.success('Using Harbour’s own registration')
      onSaved()
    },
    onError: showError,
  })
  const b = (text: string) => <b className="text-ink">{text}</b>
  return (
    <form
      className="space-y-3 text-sm text-muted"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate()
      }}
    >
      <p>
        Harbour comes with a Microsoft registration, so you don’t need this. Use your own if you’d rather not depend on it, or if your
        organisation asks for one.
      </p>
      <ol className="list-decimal space-y-1.5 pl-5">
        <li>
          Open{' '}
          <a
            href={ENTRA}
            target="_blank"
            rel="noreferrer"
            className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
          >
            App registrations
          </a>{' '}
          in Microsoft Entra and choose {b('New registration')}. A personal account needs a{' '}
          <a
            href={AZURE}
            target="_blank"
            rel="noreferrer"
            className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
          >
            free Azure account
          </a>{' '}
          first.
        </li>
        <li>Call it Harbour. Under {b('Supported account types')}, choose {b('Any Entra ID Tenant + Personal Microsoft accounts')}.</li>
        <li>
          Under {b('Authentication')}, open {b('Settings')}, turn on {b('Allow public client flows')} and save.
        </li>
        <li>Copy the {b('Application (client) ID')} from its overview and paste it here.</li>
      </ol>
      <Field label="Application (client) ID">
        <input
          className="field"
          value={id}
          onChange={(e) => setId(e.target.value)}
          aria-label="Application (client) ID"
          placeholder="00000000-0000-0000-0000-000000000000"
          autoComplete="off"
          spellCheck={false}
        />
      </Field>
      {withSecret ? (
        <>
          <Field label="Client secret">
            <input
              className="field"
              type="password"
              value={secret}
              onChange={(e) => setSecret(e.target.value)}
              aria-label="Client secret"
              autoComplete="off"
            />
          </Field>
          <p>
            With a secret, Microsoft sends you back to Harbour rather than showing a code. Add this as a redirect address of the kind{' '}
            {b('Web')}: <CodeCopy text={redirectUri} />
          </p>
        </>
      ) : (
        <button type="button" onClick={() => setWithSecret(true)} className="text-xs text-muted hover:text-ink hover:underline">
          I have a client secret
        </button>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button disabled={!id.trim() || (withSecret && !secret.trim()) || save.isPending} className="btn-primary flex">
          {save.isPending && <Loader2 size={15} className="animate-spin" />} Save
        </button>
        {own && (
          <button type="button" onClick={() => drop.mutate()} disabled={drop.isPending} className="btn-outline">
            Use Harbour’s
          </button>
        )}
        <button type="button" onClick={onCancel} className="btn-text">
          Cancel
        </button>
      </div>
    </form>
  )
}

/** Asks Microsoft for a sign-in, and shows the code to type there until it has been typed. */
export function useOutlookSignIn(onAdded: (account: MailAccount) => void) {
  const [waiting, setWaiting] = useState<OutlookSignIn | null>(null)
  const start = useMutation({
    mutationFn: () => api.outlookConnect(),
    onSuccess: (s) => {
      if (s.id && s.code) setWaiting(s)
      else window.location.href = s.url
    },
    onError: showError,
  })
  const code: ReactNode = waiting && (
    <TypeCode
      key={waiting.id}
      signIn={waiting}
      onDone={(account) => {
        setWaiting(null)
        if (account) onAdded(account)
      }}
    />
  )
  return { start: () => start.mutate(), starting: start.isPending, waiting: !!waiting, code }
}

/** Microsoft says how often it may be asked, and the server keeps to that whatever is asked of it here. */
const ASK_EVERY = 3000

/** Microsoft said no, or the code ran out. Anything else, such as a dropped connection, passes. */
const refused = (error: unknown) => error instanceof ApiError && error.status === 400

function TypeCode({ signIn, onDone }: { signIn: OutlookSignIn; onDone: (account: MailAccount | null) => void }) {
  const asked = useQuery({
    queryKey: ['outlook-sign-in', signIn.id],
    queryFn: () => api.outlookConnected(signIn.id!),
    refetchInterval: (q) => (q.state.data?.done || refused(q.state.error) ? false : ASK_EVERY),
    // The code is typed in another window, which leaves this one out of sight.
    refetchIntervalInBackground: true,
    retry: false,
    gcTime: 0,
  })
  const { data, error } = asked
  const finish = useEffectEvent(() => {
    if (refused(error)) {
      showError(error)
      onDone(null)
    } else if (data?.done) onDone(data.account)
  })
  useEffect(() => finish(), [data, error])
  return (
    <div className="animate-enter space-y-3 rounded-xl bg-raised/60 p-4 text-sm" role="group" aria-label="Sign in to Microsoft">
      <p>Copy this code, then type it at Microsoft’s page and sign in to the account you want to add.</p>
      <CodeCopy text={signIn.code!} />
      <div className="flex flex-wrap items-center gap-3">
        <a href={signIn.url} target="_blank" rel="noopener noreferrer" className="btn-primary">
          <ExternalLink size={14} /> Open Microsoft
        </a>
        <button onClick={() => onDone(null)} className="btn-text">
          Cancel
        </button>
        <span className="flex items-center gap-1.5 text-xs text-faint">
          <Loader2 size={12} className="animate-spin" /> Waiting for the code
        </span>
      </div>
    </div>
  )
}
