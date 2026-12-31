import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { ChevronRight, Mail, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type GmailStatus } from '../../../api'
import { ago } from '../../../lib/format'
import { Card } from '../parts'
import { useGoogleConnect } from '../../../lib/useGoogleConnect'
import { showError } from '../../../lib/showError'
import { withoutTheWay } from './services'
import { Problem, ReconnectButton, FixLink } from './Problem'

function GmailLabels({ account = 'main', email, what }: { account?: string; email?: string; what: 'labels' | 'folders' }) {
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const labels = useQuery({ queryKey: ['gmail', 'labels', account], queryFn: () => api.gmailLabels(account), enabled: open })
  const toggle = useMutation({
    mutationFn: ({ id, leftOut }: { id: string; leftOut: boolean }) => api.gmailLeaveOut(id, leftOut, account),
    onSuccess: (r, { leftOut }) => {
      for (const key of ['gmail', 'items', 'stats']) qc.invalidateQueries({ queryKey: [key] })
      toast.success(
        leftOut
          ? `Left out; ${r.dropped.toLocaleString()} emails removed from Harbour`
          : 'Brought back; its mail is read in the background',
      )
    },
    onError: showError,
  })
  const list = labels.data?.labels ?? []
  return (
    <div className="text-xs">
      <button onClick={() => setOpen((o) => !o)} className="tap flex items-center gap-1 text-muted hover:text-ink">
        <ChevronRight size={12} className={clsx('transition-transform duration-300 ease-spring', open && 'rotate-90')} />
        Leave out {what}{email ? ` in ${email}` : ''}
      </button>
      {open && (
        <div className="mt-2 space-y-1 pl-4">
          {labels.isLoading && <p className="text-faint">Loading…</p>}
          {labels.isError && <p className="text-danger">{(labels.error as Error).message}</p>}
          {labels.isSuccess && !list.length && <p className="text-faint">None of your own yet.</p>}
          {list.map((l) => (
            <label key={l.id} className="flex cursor-pointer items-center gap-2 py-0.5 text-muted">
              <input
                type="checkbox"
                checked={l.left_out}
                disabled={toggle.isPending}
                onChange={(e) => toggle.mutate({ id: l.id, leftOut: e.target.checked })}
                className="size-3.5"
              />
              <span className="truncate">{l.name}</span>
            </label>
          ))}
          {list.length > 0 && <p className="pt-1 text-faint">Mail in what you tick stays out of Harbour.</p>}
        </div>
      )}
    </div>
  )
}

export function Gmail() {
  const qc = useQueryClient()
  const status = useQuery({
    queryKey: ['gmail', 'status'],
    queryFn: api.gmailStatus,
    refetchInterval: (q) => ((q.state.data?.accounts ?? [q.state.data]).some((a) => a?.syncing) ? 3000 : 30000),
  })
  const sync = async () => {
    try {
      await api.gmailSync()
      toast.success('Checking for new mail')
      qc.invalidateQueries({ queryKey: ['gmail'] })
    } catch (e) {
      showError(e)
    }
  }
  const s = status.data
  const accounts = s?.accounts ?? (s ? [s] : [])
  const several = accounts.length > 1
  const n = (x: number) => x.toLocaleString()

  return (
    <Card icon={<Mail size={18} />} title="Email in search" description="Search your email alongside your notes.">
      <div className="space-y-3">
        {!s && <p className="text-sm text-muted">Loading…</p>}
        {accounts.map((a) => (
          <GmailAccountStatus key={a.account ?? 'main'} s={a} several={several} n={n} />
        ))}
        <p className="text-xs text-faint">
          Social, spam, trash and drafts are left out, and promotions apart from receipts. New mail is picked up every few minutes. To take an
          account’s mail out of Harbour, turn it off above.
        </p>
        {s?.attachments && (s.attachments.read > 0 || s.attachments.waiting > 0) && (
          <p className="text-xs text-faint">
            Text read from {n(s.attachments.read)} attachments
            {s.attachments.waiting > 0 ? `; ${n(s.attachments.waiting)} emails still to read` : ''}. Only the text is kept; the files stay
            in your mailbox.
          </p>
        )}
        <button onClick={sync} className="btn-outline btn-small">
          <RefreshCw size={12} className={clsx(accounts.some((a) => a.syncing) && 'animate-spin')} /> Sync now
        </button>
      </div>
    </Card>
  )
}

/** How reading one account's mail is going. */
function GmailAccountStatus({ s, several, n }: { s: GmailStatus; several: boolean; n: (x: number) => string }) {
  const connect = useGoogleConnect(() => api.googleSignInAgain(s.account))
  // Others are signed in to again where they're listed.
  const google = !s.provider || s.provider === 'Gmail'
  return (
    <div className="space-y-1.5">
      {s.error && (
        <Problem>
          <span className="min-w-0 flex-1">
            {several && s.address ? `${s.address}: ` : ''}
            {withoutTheWay(s.error.text)}
          </span>
          {s.error.link && <FixLink href={s.error.link}>Turn on the Gmail API</FixLink>}
          {s.error.reconnect && google && <ReconnectButton onClick={() => connect.mutate()} />}
        </Problem>
      )}
      <p className="text-sm text-muted">
        {s.indexed
          ? `${n(s.messages)} emails searchable${s.address ? ` from ${s.address}` : ''}${s.last_sync ? `, synced ${ago(s.last_sync)}` : ''}.`
          : s.syncing
            ? `Reading ${s.address ?? 'your mail'}… ${n(s.messages)} emails read${s.scanned > s.messages ? ` of ${n(s.scanned)} found` : ''} so far.`
            : s.error
              ? `No emails read yet${s.address ? ` from ${s.address}` : ''}.`
              : `Waiting to read ${s.address ?? 'your mail'}.`}
      </p>
      {s.indexed && <GmailLabels account={s.account ?? 'main'} email={several ? (s.address ?? undefined) : undefined} what={google ? 'labels' : 'folders'} />}
    </div>
  )
}
