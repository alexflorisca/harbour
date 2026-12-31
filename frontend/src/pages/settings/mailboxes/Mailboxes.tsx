// Settings: email accounts that aren't Google's.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AtSign, Loader2, Plus } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type MailAccount } from '../../../api'
import { ask } from '../../../lib/ask'
import { showError } from '../../../lib/showError'
import AccountLabel from '../AccountLabel'
import { Problem } from '../google/Problem'
import { Card, Switch } from '../parts'
import { OutlookSetup, useOutlookSignIn } from './Outlook'
import { PasswordForm } from './Password'

export function Mailboxes() {
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['mailboxes'], queryFn: api.mailboxes })
  const [settingUp, setSettingUp] = useState(false)
  // The account whose password is being typed: a new one, or one that is there already.
  const [typing, setTyping] = useState<MailAccount | 'new' | null>(null)
  const refresh = () => {
    for (const key of ['mailboxes', 'capabilities', 'gmail', 'mail', 'mail-labels', 'mail-find', 'items', 'stats'])
      qc.invalidateQueries({ queryKey: [key] })
  }
  const outlook = useOutlookSignIn((account) => {
    refresh()
    toast.success(`${account.email} connected`, { description: 'Harbour reads its mail in the background.' })
  })
  const accounts = list.data?.accounts ?? []
  const can = list.data?.outlook
  const add = () => (can?.configured ? outlook.start() : setSettingUp(true))

  return (
    <Card
      icon={<AtSign size={18} />}
      title="Other email accounts"
      description="Read and answer mail from Outlook, iCloud, Yahoo, Fastmail and others on the Email page, beside Gmail or without it."
    >
      {accounts.length > 0 && (
        <ul className="space-y-2">
          {accounts.map((a) => (
            <Row key={a.id} account={a} onChanged={refresh} onSignIn={() => (a.kind === 'imap' ? setTyping(a) : outlook.start())} />
          ))}
        </ul>
      )}
      {settingUp && can?.can_set_up && (
        <OutlookSetup
          redirectUri={can.redirect_uri}
          own={can.own}
          onCancel={() => setSettingUp(false)}
          onSaved={() => {
            setSettingUp(false)
            refresh()
          }}
        />
      )}
      {outlook.code}
      {can && !outlook.waiting && !settingUp && (
        <>
          <div className="flex flex-wrap gap-2">
            {(can.configured || can.can_set_up) && (
              <button onClick={add} disabled={outlook.starting} className="btn-outline flex">
                {outlook.starting ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Add an Outlook account
              </button>
            )}
            <button onClick={() => setTyping('new')} className="btn-outline flex">
              <Plus size={15} /> Add another provider
            </button>
          </div>
          <p className="text-xs text-faint">
            Work and school accounts may need an administrator to allow Harbour first. Nothing is ever deleted for good, and nothing is sent
            unless you send it.
          </p>
          {can.configured && can.can_set_up && (
            <button onClick={() => setSettingUp(true)} className="text-xs text-muted hover:text-ink hover:underline">
              {can.own ? 'Change your Microsoft registration' : 'Use your own Microsoft registration'}
            </button>
          )}
        </>
      )}
      {typing && (
        <PasswordForm
          providers={list.data?.providers ?? []}
          again={typing === 'new' ? undefined : typing}
          onConnected={() => {
            setTyping(null)
            refresh()
          }}
          onClose={() => setTyping(null)}
        />
      )}
      {list.isError && <p className="text-sm text-muted">Couldn’t load your email accounts. {(list.error as Error).message}</p>}
    </Card>
  )
}

function Row({ account, onChanged, onSignIn }: { account: MailAccount; onChanged: () => void; onSignIn: () => void }) {
  const byPassword = account.kind === 'imap'
  const kind = byPassword ? account.name : 'Outlook'
  const turn = useMutation({
    mutationFn: (on: boolean) => api.mailboxOn(account.id, on),
    onSuccess: (a) => {
      onChanged()
      toast.success(a.on ? `${a.email} is on` : `${a.email} is off`, {
        description: a.on ? 'Harbour reads its mail in the background.' : `Its mail has left Harbour. Nothing in ${kind} changes.`,
      })
    },
    onError: showError,
  })
  const remove = useMutation({
    mutationFn: () => api.mailboxRemove(account.id),
    onSuccess: () => {
      onChanged()
      toast.success(`${account.email} disconnected`)
    },
    onError: showError,
  })
  const toggle = async (on: boolean) => {
    const sure =
      on ||
      (await ask({
        title: `Turn off ${account.email}?`,
        body: `Its emails leave search and the Email page. Nothing in ${kind} changes, and turning it on again reads them afresh.`,
        action: 'Turn off',
      }))
    if (sure) turn.mutate(on)
  }
  const disconnect = async () => {
    const sure = await ask({
      title: `Disconnect ${account.email}?`,
      body: `Its mail leaves Harbour. Nothing in ${kind} changes.`,
      action: 'Disconnect',
      danger: true,
    })
    if (sure) remove.mutate()
  }
  return (
    <li className="space-y-2 rounded-lg border border-line px-3 py-2.5">
      <div className="flex items-center gap-2">
        <span aria-hidden className="flex size-6 shrink-0 items-center justify-center rounded-full bg-raised text-xs font-medium text-muted">
          {account.email[0]?.toUpperCase() ?? '?'}
        </span>
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{account.email}</span>
        <span className="shrink-0 text-xs text-faint">{kind}</span>
        <Switch label={`Read mail from ${account.email}`} on={account.on} disabled={turn.isPending} onChange={(on) => void toggle(on)} />
      </div>
      <AccountLabel
        key={account.label}
        id={account.id}
        email={account.email}
        label={account.label}
        save={(label) => api.mailboxLabel(account.id, label)}
        onChanged={onChanged}
      />
      {account.error && (
        <div className="ml-8">
          <Problem>
            <span className="min-w-0 flex-1">{account.error.replace(/\s*Sign in again in Settings\.$/, '')}</span>
            <button onClick={onSignIn} className="btn-fix ml-auto shrink-0">
              Sign in again
            </button>
          </Problem>
        </div>
      )}
      {byPassword && account.on && !account.error && <Lacking account={account} />}
      <div className="flex flex-wrap gap-2 pt-1 pl-8">
        {!account.error && (
          <button onClick={onSignIn} aria-label={`Sign in again to ${account.email}`} className="btn-outline btn-small">
            {byPassword ? 'Change password' : 'Sign in again'}
          </button>
        )}
        <button
          onClick={() => void disconnect()}
          disabled={remove.isPending}
          aria-label={`Disconnect ${account.email}`}
          className="btn-outline btn-small text-danger hover:bg-danger-soft"
        >
          {remove.isPending && <Loader2 size={12} className="animate-spin" />} Disconnect
        </button>
      </div>
    </li>
  )
}

/** What a mailbox hasn't got that Harbour needs, and the way to put it right where there is one. */
function Lacking({ account }: { account: MailAccount }) {
  const qc = useQueryClient()
  const key = ['mailbox-folders', account.id]
  const missing = useQuery({ queryKey: key, queryFn: () => api.mailboxFolders(account.id), enabled: account.can_act }).data?.missing ?? []
  const make = useMutation({
    mutationFn: () => api.mailboxMakeFolders(account.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: showError,
  })
  if (!account.can_act)
    return (
      <p className="ml-8 text-xs text-muted">
        Read and answer only: this mail server has no safe way to move an email, so archiving and the trash stay off.
      </p>
    )
  if (!missing.length) return null
  const names = new Intl.ListFormat('en-GB').format(missing)
  return (
    <div className="ml-8">
      <Problem>
        <span className="min-w-0 flex-1">
          {account.name} has no folder called {names}, which Harbour needs to put mail there.
        </span>
        <button onClick={() => make.mutate()} disabled={make.isPending} className="btn-fix ml-auto shrink-0">
          {missing.length > 1 ? 'Make them' : 'Make it'}
        </button>
      </Problem>
    </div>
  )
}
