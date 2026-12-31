import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, type TaskList } from '../../api'
import { copyInvite } from '../../lib/invite'
import { showError } from '../../lib/showError'
import Avatar from '../Avatar'
import { PlaceholderRows } from '../Placeholder'
import SheetHeader from '../SheetHeader'
import Sheet from '../Sheet'

const button = 'press shrink-0 rounded-full px-3 py-1.5 text-sm font-medium transition disabled:opacity-50'

/** Who a task list is shared with, to change; or, for a list someone else shared, a way to leave it. */
export function ShareList({ list, onClose, onLeft }: { list: TaskList; onClose: () => void; onLeft: () => void }) {
  return list.shared_by ? (
    <SharedWithMe list={list} by={list.shared_by} onClose={onClose} onLeft={onLeft} />
  ) : (
    <ShareMine name={list.name} onClose={onClose} />
  )
}

function SharedWithMe({ list, by, onClose, onLeft }: { list: TaskList; by: string; onClose: () => void; onLeft: () => void }) {
  const qc = useQueryClient()
  const leave = useMutation({
    mutationFn: () => api.leaveList(list.name),
    onSuccess: () => {
      onLeft()
      void qc.invalidateQueries({ queryKey: ['tasks'] })
      for (const key of ['brief', 'stats', 'calendar']) void qc.invalidateQueries({ queryKey: [key] })
    },
    onError: showError,
  })
  return (
    <Sheet label="Shared list" onClose={onClose}>
      <SheetHeader title={`Shared by ${by}`} onClose={onClose} />
      <p className="mt-1 text-sm text-muted">
        You both see this list and can add, change and tick off what’s on it. If you leave, it stays with {by}, who can share it again.
      </p>
      <button onClick={() => leave.mutate()} disabled={leave.isPending} className="btn-outline mt-5 w-full">
        Leave this list
      </button>
    </Sheet>
  )
}

function ShareMine({ name, onClose }: { name: string; onClose: () => void }) {
  const qc = useQueryClient()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const owner = !!caps.data?.account?.owner
  const people = useQuery({ queryKey: ['list-people', name], queryFn: () => api.listPeople(name) })
  const [email, setEmail] = useState('')
  const change = useMutation({
    mutationFn: ({ to, shared }: { to: string; shared: boolean }) => (shared ? api.shareList(name, to) : api.unshareList(name, to)),
    onSuccess: async (_, { to, shared }) => {
      void qc.invalidateQueries({ queryKey: ['tasks'] })
      const now = await qc.fetchQuery({ queryKey: ['list-people', name], queryFn: () => api.listPeople(name), staleTime: 0 })
      if (!shared) return
      setEmail('')
      if (now.some((p) => p.email === to && !p.joined)) {
        void qc.invalidateQueries({ queryKey: ['people'] })
        void copyInvite(to, `Invited ${to}`)
      }
    },
    onError: showError,
  })
  const typed = email.trim().toLowerCase()

  return (
    <Sheet
      label="Share list"
      onClose={onClose}
      swipeToClose={!typed}
      onSubmit={(e) => {
        e.preventDefault()
        if (typed) change.mutate({ to: typed, shared: true })
      }}
    >
      <SheetHeader title={`Share “${name}”`} onClose={onClose} />
      <p className="mt-1 text-sm text-muted">
        They can add, change, tick off and delete what’s on this list. Everything else in your Harbour stays private.
      </p>
      {people.isPending && <PlaceholderRows rows={2} lines={1} className="mt-3" />}
      {people.isError && <p className="mt-3 text-sm text-muted">{(people.error as Error).message}</p>}
      {people.data && (
        <div className="min-h-0 overflow-y-auto">
          <ul className="mt-4 space-y-1">
            {people.data.map((p) => (
              <li key={p.email} className="flex items-center gap-3 py-1">
                <Avatar photo={p.picture} className="size-8" />
                <div className="min-w-0 flex-1 text-sm">
                  <div className="truncate">{p.name || p.email}</div>
                  {!p.joined ? (
                    <div className="truncate text-xs text-faint">
                      Hasn’t joined yet
                      {owner && (
                        <>
                          {' · '}
                          <button type="button" onClick={() => void copyInvite(p.email)} className="tap relative text-accent">
                            Copy invite
                          </button>
                        </>
                      )}
                    </div>
                  ) : (
                    p.name && <div className="truncate text-xs text-faint">{p.email}</div>
                  )}
                </div>
                <button
                  type="button"
                  disabled={change.isPending}
                  aria-label={`${p.shared ? 'Stop sharing with' : 'Share with'} ${p.name || p.email}`}
                  onClick={() => change.mutate({ to: p.email, shared: !p.shared })}
                  className={p.shared ? `${button} text-muted hover:bg-raised` : `${button} bg-accent-soft text-accent`}
                >
                  {p.shared ? 'Stop sharing' : 'Share'}
                </button>
              </li>
            ))}
          </ul>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoCapitalize="off"
            placeholder={people.data.length ? 'Someone else’s Google address' : 'Their Google address'}
            aria-label="Google address of who to share with"
            className="field mt-3"
          />
          {typed && (
            <button type="submit" disabled={!/^\S+@\S+\.\S+$/.test(typed) || change.isPending} className="btn-primary mt-3 w-full">
              Share
            </button>
          )}
          {owner && (
            <p className="mt-2 text-xs text-faint">
              Someone new gets a Harbour of their own on this server, and this list is in it when they first sign in.
            </p>
          )}
        </div>
      )}
    </Sheet>
  )
}
