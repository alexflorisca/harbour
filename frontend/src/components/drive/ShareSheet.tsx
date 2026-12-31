import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, ChevronDown, Link2 } from 'lucide-react'
import { useId, useState } from 'react'
import { toast } from 'sonner'
import Choose from '../Choose'
import { api, type DriveRole, type DriveSharing } from '../../api'
import { showError } from '../../lib/showError'
import Avatar from '../Avatar'
import { PlaceholderRows } from '../Placeholder'
import SheetHeader from '../SheetHeader'
import Sheet from '../Sheet'
import { copyText } from '../../lib/copy'

const ROLES: [DriveRole, string][] = [
  ['reader', 'Can view'],
  ['commenter', 'Can comment'],
  ['writer', 'Can edit'],
]
const select = 'flex shrink-0 items-center gap-1 rounded-lg bg-transparent px-2 py-1.5 text-sm text-muted hover:bg-raised hover:text-ink'

/** Who can open a file or folder in Drive, to change or add to. */
export function ShareSheet({ id, name, onClose }: { id: string; name: string; onClose: () => void }) {
  const qc = useQueryClient()
  const key = ['drive-file', id, 'sharing']
  const sharing = useQuery({ queryKey: key, queryFn: () => api.driveSharing(id) })
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<DriveRole>('reader')
  const list = useId()
  const known = useQuery({
    queryKey: ['contacts', 'share', email.trim()],
    queryFn: () => api.contacts(email.trim()),
    enabled: email.trim().length > 1 && !email.includes('@'),
    staleTime: 60_000,
  })
  const [copied, setCopied] = useState(false)
  // Each change comes back with everyone who then has the file.
  const change = useMutation({
    mutationFn: (what: () => Promise<DriveSharing>) => what(),
    onSuccess: (now) => qc.setQueryData(key, now),
    onError: showError,
  })
  const give = () => {
    const to = email.trim()
    if (!to || change.isPending) return
    change.mutate(() => api.driveShare(id, to, role), {
      onSuccess: () => {
        setEmail('')
        toast.success(`Shared with ${to}`, { description: 'Google emails them a link to it.' })
      },
    })
  }
  const data = sharing.data
  const copy = async () => {
    if (!(await copyText(data!.web_link!))) return
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }
  return (
    <Sheet
      label="Share"
      onClose={onClose}
      swipeToClose={!email.trim()}
      onSubmit={(e) => {
        e.preventDefault()
        give()
      }}
    >
      <SheetHeader title={`Share “${name}”`} onClose={onClose} />
      {sharing.isPending && <PlaceholderRows rows={3} lines={1} className="mt-3" />}
      {sharing.isError && <p className="mt-2 text-sm text-muted">{(sharing.error as Error).message}</p>}
      {data && (
        <div className="min-h-0 overflow-y-auto">
          <div className="mt-4 flex items-center gap-1 rounded-lg bg-raised pr-1">
            <input
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              list={list}
              inputMode="email"
              autoCapitalize="off"
              placeholder="Email address"
              aria-label="Email address of who to share with"
              className="min-w-0 flex-1 bg-transparent px-3 py-2.5 text-[0.9375rem] outline-none placeholder:text-faint md:text-sm"
            />
            <datalist id={list}>
              {known.data?.slice(0, 8).flatMap((c) =>
                c.emails.map((address) => (
                  <option key={address} value={address}>
                    {c.name}
                  </option>
                )),
              )}
            </datalist>
            <RoleSelect value={role} onChange={(r) => r && setRole(r)} label="What they can do" />
          </div>
          {email.trim() && (
            <button type="submit" disabled={!/^\S+@\S+\.\S+$/.test(email.trim()) || change.isPending} className="btn-primary mt-3 w-full">
              Share
            </button>
          )}

          <ul className="mt-4 space-y-1">
            {data.people.map((p) => (
              <li key={p.id} className="flex items-center gap-3 py-1">
                <Avatar className="size-8" />
                <div className="min-w-0 flex-1 text-sm">
                  <div className="truncate">{p.name || p.email}</div>
                  {p.name && p.email && <div className="truncate text-xs text-faint">{p.email}</div>}
                </div>
                {ROLES.some(([r]) => r === p.role) ? (
                  <RoleSelect
                    value={p.role as DriveRole}
                    onChange={(r) => change.mutate(() => api.driveShareRole(id, p.id, r))}
                    label={`What ${p.name || p.email} can do`}
                    none="Remove"
                  />
                ) : (
                  <span className="px-2 text-sm text-faint">{p.role === 'owner' ? 'Owner' : 'Manager'}</span>
                )}
              </li>
            ))}
          </ul>

          <div className="mt-3 flex items-center gap-3 border-t border-line pt-3">
            <span className="grid size-8 shrink-0 place-items-center rounded-full bg-raised text-muted">
              <Link2 size={15} />
            </span>
            <span className="min-w-0 flex-1 text-sm">Anyone with the link</span>
            <RoleSelect
              value={data.link}
              onChange={(r) => change.mutate(() => api.driveShareLink(id, r))}
              label="What anyone with the link can do"
              none="Can’t open it"
            />
          </div>
          {data.web_link && (
            <button type="button" onClick={copy} className="btn-outline mt-4 flex w-full">
              {copied ? <Check size={15} /> : <Link2 size={15} />} {copied ? 'Copied' : 'Copy link'}
            </button>
          )}
        </div>
      )}
    </Sheet>
  )
}

function RoleSelect({
  value,
  onChange,
  label,
  none,
}: {
  value: DriveRole | null
  onChange: (role: DriveRole | null) => void
  label: string
  /** The choice that lets them do nothing. */
  none?: string
}) {
  return (
    <Choose
      label={label}
      value={value ?? ''}
      options={[...ROLES.map(([r, words]) => ({ value: r as string, label: words })), ...(none ? [{ value: '', label: none }] : [])]}
      onChange={(r) => onChange((r || null) as DriveRole | null)}
      className={select}
    >
      {ROLES.find(([r]) => r === value)?.[1] ?? none} <ChevronDown size={13} className="shrink-0" />
    </Choose>
  )
}
