import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import { api, type GoogleAccount, type GoogleService } from '../../../api'
import { ask } from '../../../lib/ask'
import { showError } from '../../../lib/showError'
import { useGoogleConnect } from '../../../lib/useGoogleConnect'
import AccountLabel from '../AccountLabel'
import { listed, ACCOUNT_SERVICES, withoutTheWay } from './services'
import { ReconnectButton } from './Problem'

/** One Google account, with a box for each of Gmail, Drive and Calendar (Harbour uses only what is ticked), and
 *  signing in to it again or disconnecting it. */
export function GoogleAccountRow({
  account,
  onChanged,
}: {
  account: GoogleAccount
  onChanged: () => void
}) {
  const qc = useQueryClient()
  const name = account.email || 'Google account'
  const set = useMutation({
    mutationFn: ({ service, on }: { service: GoogleService; on: boolean }) => api.googleSetService(account.id, service, on),
    onSuccess: (_, { service, on }) => {
      onChanged()
      const label = ACCOUNT_SERVICES.find((s) => s.key === service)!.label
      toast.success(on ? `${label} on for ${account.email}` : `${label} off for ${account.email}`, {
        description: on ? 'Harbour reads it in the background.' : 'What Harbour had read from it is gone. Nothing in Google changes.',
      })
    },
    onError: showError,
  })
  const signIn = useGoogleConnect(() => api.googleSignInAgain(account.id))
  const disconnect = useMutation({
    mutationFn: (forget: boolean) => (account.main ? api.gdriveDisconnect(forget) : api.googleRemoveAccount(account.id)),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['google'] })
      onChanged()
      toast.success(`${name} disconnected`)
    },
    onError: showError,
  })
  const askToDisconnect = async () => {
    const sure = await ask({
      title: `Disconnect ${name}?`,
      body: account.main
        ? 'Its Drive, Gmail, Calendar and Contacts stop syncing. Any other accounts stay.'
        : 'Its mail and files leave Harbour. Nothing in the Google account changes.',
      action: 'Disconnect',
      danger: true,
    })
    if (!sure) return
    const forget =
      account.main &&
      (await ask({
        title: 'Remove Drive files from search too?',
        body: 'Your files in Drive aren’t touched either way.',
        action: 'Remove',
        cancel: 'Keep them',
      }))
    disconnect.mutate(forget)
  }
  const toggle = async (service: GoogleService, on: boolean) => {
    const label = ACCOUNT_SERVICES.find((s) => s.key === service)!.label
    if (
      !on &&
      service !== 'calendar' &&
      !(await ask({
        title: `Turn off ${label} for ${account.email}?`,
        body:
          service === 'gmail'
            ? 'Its emails leave search and the Email page. Nothing in Gmail changes, and ticking it again reads them afresh.'
            : 'Its files leave search. Nothing in Drive changes, and ticking it again reads them afresh.',
        action: 'Turn off',
      }))
    )
      return
    set.mutate({ service, on })
  }
  const notAllowed = ACCOUNT_SERVICES.filter((s) => account.services[s.key].on && !account.services[s.key].granted)
  const problem = !!account.error || notAllowed.length > 0

  return (
    <li className="space-y-2 rounded-lg border border-line px-3 py-2.5">
      <div className="flex items-center gap-2">
        {account.picture ? (
          <img src={account.picture} alt="" referrerPolicy="no-referrer" className="size-6 rounded-full" />
        ) : (
          <span className="flex size-6 items-center justify-center rounded-full bg-raised text-xs font-medium text-muted">
            {(account.email || '?')[0].toUpperCase()}
          </span>
        )}
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{name}</span>
        {account.main && <span className="shrink-0 rounded-full bg-raised px-2 py-0.5 text-[11px] text-faint">Sign-in account</span>}
      </div>
      {/* Keyed by the saved label, so a change from elsewhere shows here. */}
      <AccountLabel
        key={account.label}
        id={account.id}
        email={account.email}
        label={account.label}
        save={(label) => api.googleSetLabel(account.id, label)}
        onChanged={onChanged}
      />
      <div className="flex flex-wrap gap-x-4 gap-y-1.5 pl-8">
        {ACCOUNT_SERVICES.map((s) => (
          <label key={s.key} className="flex cursor-pointer items-center gap-1.5 text-sm text-muted">
            <input
              type="checkbox"
              checked={account.services[s.key].on}
              disabled={set.isPending}
              onChange={(e) => toggle(s.key, e.target.checked)}
              className="size-4"
            />
            {s.icon} {s.label}
          </label>
        ))}
      </div>
      {problem && (
        <div className="ml-8 flex flex-wrap items-center gap-2 rounded-xl bg-accent-soft px-3 py-2 text-xs">
          <span className="min-w-0 flex-1">
            {account.error
              ? withoutTheWay(account.error)
              : `Google didn’t allow ${listed(notAllowed.map((s) => s.label))}. Reconnect and leave ${notAllowed.length > 1 ? 'those boxes' : 'that box'} ticked; if Google shows an error, enable the ${listed(notAllowed.map((s) => s.api))} in Google Cloud Console first.`}
          </span>
          <ReconnectButton onClick={() => signIn.mutate()} />
        </div>
      )}
      <div className="flex flex-wrap gap-2 pt-1 pl-8">
        {/* With something wrong, Reconnect above is the same thing. */}
        {!problem && (
          <button
            onClick={() => signIn.mutate()}
            disabled={signIn.isPending}
            aria-label={`Sign in again to ${name}`}
            className="btn-outline btn-small"
          >
            {signIn.isPending && <Loader2 size={12} className="animate-spin" />} Sign in again
          </button>
        )}
        <button
          onClick={askToDisconnect}
          disabled={disconnect.isPending}
          aria-label={`Disconnect ${name}`}
          className="btn-outline btn-small text-danger hover:bg-danger-soft"
        >
          {disconnect.isPending && <Loader2 size={12} className="animate-spin" />} Disconnect
        </button>
      </div>
    </li>
  )
}
