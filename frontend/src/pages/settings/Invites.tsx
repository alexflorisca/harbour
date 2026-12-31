// Settings: inviting people to this Harbour, and who has joined.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, Users } from 'lucide-react'
import { useState } from 'react'
import { api } from '../../api'
import { ago } from '../../lib/format'
import { ask } from '../../lib/ask'
import { copyInvite } from '../../lib/invite'
import { Card } from './parts'
import { showError } from '../../lib/showError'

export function Invites({ me }: { me: string }) {
  const qc = useQueryClient()
  const people = useQuery({ queryKey: ['people'], queryFn: api.people })
  const [email, setEmail] = useState('')
  const refresh = () => qc.invalidateQueries({ queryKey: ['people'] })
  const invite = useMutation({
    mutationFn: api.invite,
    onSuccess: () => {
      copyInvite(email.trim().toLowerCase(), `Invited ${email}`)
      setEmail('')
      refresh()
    },
    onError: showError,
  })
  const cancel = useMutation({ mutationFn: api.cancelInvite, onSuccess: refresh })
  const remove = useMutation({ mutationFn: api.removePerson, onSuccess: refresh })

  return (
    <Card
      icon={<Users size={18} />}
      title="Invites"
      description="Invite friends to their own Harbour on this server. Each person signs in with Google and only sees their own notes, and any task lists shared with them."
    >
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (email.trim()) invite.mutate(email.trim())
        }}
      >
        <input
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          aria-label="Email address to invite"
          placeholder="friend@gmail.com"
          className="field flex-1"
        />
        <button className="btn-primary flex">{invite.isPending && <Loader2 size={15} className="animate-spin" />} Invite</button>
      </form>
      <p className="text-xs text-faint">
        Then send them the invite: they open the link and sign in with Google, and that’s it. If your Google app is still in Testing, add
        them as a test user in{' '}
        <a href="https://console.cloud.google.com/auth/audience" target="_blank" rel="noreferrer" className="underline hover:text-ink">
          Google Cloud
        </a>{' '}
        first, or publish it so their connection doesn’t expire after 7 days.
      </p>
      <ul className="divide-y divide-line text-sm">
        {people.data?.users.map((u) => (
          <li key={u.id} className="flex items-center gap-3 py-2">
            <span className="min-w-0 flex-1 truncate">
              {u.name || u.email} <span className="text-faint">{u.name ? u.email : ''}</span>
            </span>
            <span className="shrink-0 text-xs text-faint">{u.last_seen ? `seen ${ago(u.last_seen)}` : 'signed up'}</span>
            {u.id !== me && (
              <button
                onClick={async () =>
                  (await ask({
                    title: `Stop ${u.email} signing in?`,
                    body: 'Their notes stay on the server until you delete them.',
                    action: 'Stop access',
                    danger: true,
                  })) && remove.mutate(u.id)
                }
                className="shrink-0 text-xs text-faint hover:text-danger"
              >
                Remove
              </button>
            )}
          </li>
        ))}
        {people.data?.invites.map((i) => (
          <li key={i.email} className="flex items-center gap-3 py-2">
            <span className="min-w-0 flex-1 truncate text-muted">{i.email}</span>
            <span className="shrink-0 text-xs text-faint">invited {ago(i.invited_at)}</span>
            <button onClick={() => copyInvite(i.email)} className="tap shrink-0 text-xs text-accent hover:underline">
              Copy invite
            </button>
            <button onClick={() => cancel.mutate(i.email)} className="shrink-0 text-xs text-faint hover:text-danger">
              Cancel
            </button>
          </li>
        ))}
      </ul>
    </Card>
  )
}
