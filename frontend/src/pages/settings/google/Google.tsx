// Settings: Google accounts, and what Harbour reads from Gmail and Drive.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Globe, Loader2, Plus } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api, type Capabilities } from '../../../api'
import { showError } from '../../../lib/showError'
import { Card, CodeCopy, Field } from '../parts'
import { useGoogleConnect } from '../../../lib/useGoogleConnect'
import { GoogleAccountRow } from './AccountRow'
import { DriveSettings } from './DriveSettings'
import { InstantEmailProblem } from './InstantEmail'
import { GOOGLE_SERVICES, INSTANT_EMAIL_GUIDE, listed } from './services'

const input = 'field'
const APIS = 'drive.googleapis.com,gmail.googleapis.com,calendar-json.googleapis.com,people.googleapis.com'

function ConsoleLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <a
      href={`https://console.cloud.google.com/${to}`}
      target="_blank"
      rel="noreferrer"
      className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
    >
      {children}
    </a>
  )
}

/** How to make the Google Cloud app that Harbour signs in through, and where to paste what it gives. */
function SetupSteps({ address, onSaved }: { address: string; onSaved: () => void }) {
  const [id, setId] = useState('')
  const [secret, setSecret] = useState('')
  const save = useMutation({
    mutationFn: () => api.googleSetClient(id.trim(), secret.trim()),
    onSuccess: () => {
      toast.success('Google is set up', { description: 'Now connect your account.' })
      onSaved()
    },
    onError: showError,
  })
  // In development the page is on Vite's port, and Google comes back to the server's.
  const here = window.location.origin.replace(':5173', ':8000')
  return (
    <form
      className="space-y-3 text-sm text-muted"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate()
      }}
    >
      <p>Harbour signs in to Google through a Google Cloud project of your own. It’s free and takes about fifteen minutes, once.</p>
      {address !== here && (
        <p className="rounded-lg bg-raised px-3 py-2 text-ink">
          Google will send you back to {address}, but this page is open at {here}. Open Harbour at {address}, or set HARBOUR_PUBLIC_URL to
          the address you use and restart, before you start.
        </p>
      )}
      <ol className="list-decimal space-y-1.5 pl-5">
        <li>
          <ConsoleLink to="projectcreate">Create a project</ConsoleLink>, called Harbour or anything you like.
        </li>
        <li>
          <ConsoleLink to={`flows/enableapi?apiid=${APIS}`}>Turn on the APIs</ConsoleLink> in it: {listed(GOOGLE_SERVICES.map((s) => s.api))}.
        </li>
        <li>
          Set up the <ConsoleLink to="auth/overview">sign-in screen</ConsoleLink> with the audience <b className="text-ink">External</b>, then
          choose <b className="text-ink">Publish app</b> under <ConsoleLink to="auth/audience">Audience</ConsoleLink>. Left in testing, Google
          ends the connection every 7 days.
        </li>
        <li>
          <ConsoleLink to="auth/clients">Create a client</ConsoleLink> of type <b className="text-ink">Web application</b>, with this
          authorised redirect URI: <CodeCopy text={`${address}/api/integrations/gdrive/callback`} />
        </li>
        <li>Paste the client ID and secret it shows here. Google shows the secret only once.</li>
        <li>
          Once you’re connected,{' '}
          <a
            href={INSTANT_EMAIL_GUIDE}
            target="_blank"
            rel="noreferrer"
            className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
          >
            run one command
          </a>{' '}
          so Gmail tells Harbour the moment an email arrives.
        </li>
      </ol>
      <Field label="Client ID">
        <input
          className={input}
          value={id}
          onChange={(e) => setId(e.target.value)}
          aria-label="Client ID"
          placeholder="….apps.googleusercontent.com"
          autoComplete="off"
        />
      </Field>
      <Field label="Client secret">
        <input
          className={input}
          type="password"
          value={secret}
          onChange={(e) => setSecret(e.target.value)}
          aria-label="Client secret"
          autoComplete="off"
        />
      </Field>
      <button
        disabled={!id.trim() || !secret.trim() || save.isPending}
        className="btn-primary flex"
      >
        {save.isPending && <Loader2 size={15} className="animate-spin" />} Save
      </button>
      <p className="text-xs text-faint">
        When you connect, Google will say it hasn’t verified the app. It is your own app, so choose Advanced, then continue.
      </p>
    </form>
  )
}

export function Google({ caps }: { caps: Capabilities | undefined }) {
  const qc = useQueryClient()
  const connect = useGoogleConnect()
  const add = useGoogleConnect(api.googleAddAccount)
  const refreshAll = () => {
    for (const key of ['capabilities', 'google', 'drive', 'gmail', 'mail', 'items', 'stats', 'calendar'])
      qc.invalidateQueries({ queryKey: [key] })
  }
  const configured = !!caps?.gdrive_configured
  const connected = caps?.google_linked ?? !!caps?.gdrive_connected
  const accounts = useQuery({ queryKey: ['google', 'accounts'], queryFn: api.googleAccounts, enabled: configured })
  const list = accounts.data?.accounts ?? []
  const [changing, setChanging] = useState(false)
  const address = caps?.mcp_url.replace(/\/mcp\/$/, '') ?? window.location.origin
  const main = list.find((a) => a.main)
  const backupProblem = !!caps?.backup_problems?.some((p) => p.where === 'drive')
  const anyDrive = list.some((a) => a.services.drive.on && a.services.drive.granted)

  return (
    <Card
      icon={<Globe size={18} />}
      title="Google"
      description="Connect one or more Google accounts and tick what Harbour may use from each. Harbour only reads, apart from mail you archive or answer, and the events, files and people you add or change here."
    >
      {caps && (!configured || (changing && !connected)) && (
        <SetupSteps
          address={address}
          onSaved={() => {
            setChanging(false)
            refreshAll()
          }}
        />
      )}
      {configured && !connected && !changing && (
        <div className="flex flex-wrap items-center gap-3">
          <button onClick={() => connect.mutate()} className="btn-primary">
            {connect.isPending && <Loader2 size={15} className="animate-spin" />}
            {list.length ? 'Connect your main account' : 'Connect Google'}
          </button>
          {caps?.google_client_saved && (
            <button onClick={() => setChanging(true)} className="text-sm text-muted hover:text-ink hover:underline">
              Change the client ID
            </button>
          )}
        </div>
      )}
      {/* The others stay when the main account is disconnected. */}
      {configured && (connected || list.length > 0) && (
        <>
          <ul className="space-y-2">
            {list.map((a) => (
              <GoogleAccountRow
                key={a.id}
                account={a}
                onChanged={refreshAll}
              />
            ))}
            {accounts.isLoading && (
              <li className="flex justify-center p-3 text-faint">
                <Loader2 size={16} className="animate-spin" />
              </li>
            )}
          </ul>
          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => add.mutate()}
              className="btn-outline flex"
            >
              {add.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Add another Google account
            </button>
          </div>
          <p className="text-xs text-faint">
            {main?.email
              ? `Contacts and the Drive backup use ${main.email}, the account you sign in with.`
              : 'Contacts and the Drive backup use the account you sign in with.'}{' '}
            {caps?.contacts_connected ? '' : 'Contacts aren’t allowed yet: sign in to it again and leave the Contacts box ticked.'}
          </p>
          {connected && (anyDrive || backupProblem) && <DriveSettings onReconnect={() => connect.mutate()} />}
          {list.some((a) => a.services.gmail.on && a.services.gmail.granted) && <InstantEmailProblem />}
        </>
      )}
    </Card>
  )
}
