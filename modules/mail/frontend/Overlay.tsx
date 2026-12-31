import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useLatest } from '@/lib/useLatest'
import { api } from './api'
import { parsePeople } from './addresses'
import { KEY } from './archive'
import Compose from './Compose'
import { letter, writeTo } from './links'
import Reader from './Reader'

const useInbox = () => useQuery({ queryKey: KEY, queryFn: api.inbox })

/** An email over whatever page its link was on. */
export function OpenEmail({ id, onClose }: { id: string; onClose: () => void }) {
  const inbox = useInbox()
  return <Reader id={id} thread={null} canAct={!!inbox.data?.can_act} onClose={onClose} />
}

/** A new email to someone, over whatever page their address was on. `id` is the address, as a link to write to. */
export function OpenLetter({ id, onClose }: { id: string; onClose: () => void }) {
  const inbox = useInbox()
  const write = writeTo(id)
  const close = useLatest(onClose)
  const cannotWrite = !write || (!!inbox.data && !inbox.data.can_act)
  useEffect(() => {
    if (!cannotWrite) return
    // Harbour can't send email yet, so the computer's own mail app writes it.
    if (write) window.open(write, '_blank', 'noopener')
    close.current()
  }, [cannotWrite, write, close])
  if (!write || !inbox.data?.can_act) return null
  const l = letter(write)
  return (
    <Compose
      draftId={null}
      account={null}
      start={{
        to: parsePeople(l.to) ?? [],
        cc: parsePeople(l.cc) ?? [],
        bcc: parsePeople(l.bcc) ?? [],
        subject: l.subject,
        text: l.body,
      }}
      onClose={onClose}
    />
  )
}
