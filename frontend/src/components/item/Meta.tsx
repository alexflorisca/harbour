import { useMutationState } from '@tanstack/react-query'
import { Check } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { Item } from '../../api'
import { friendlyDate, itemIcon, itemLabel, longDate } from '../../lib/format'

/** Says when edits haven't reached the server yet, and asks before the tab closes on them. */
function SaveState({ id }: { id: string }) {
  const last = useMutationState({
    filters: { mutationKey: ['save', id] },
    select: (m) => ({ status: m.state.status, failures: m.state.failureCount, at: m.state.submittedAt }),
  }).at(-1)
  // Saves from before this note was opened aren't news, so only later ones get the "Saved" moment.
  const [openedAt] = useState(() => Date.now())
  const unsaved = last?.status === 'pending' || last?.status === 'error'
  useEffect(() => {
    if (!unsaved) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [unsaved])
  if (last?.status === 'error')
    return (
      <span className="whitespace-nowrap text-danger" title="Your text is still here and saves with your next edit">
        · Not saved
      </span>
    )
  if (last?.status === 'pending' && last.failures > 0) return <span className="whitespace-nowrap text-muted">· Retrying save…</span>
  if (last?.status === 'pending') return <span className="whitespace-nowrap">· Saving…</span>
  if (last?.status === 'success' && last.at > openedAt)
    return (
      <span key={last.at} className="flex animate-saved items-center gap-1 whitespace-nowrap">
        · Saved <Check size={12} strokeWidth={2.5} className="animate-tick text-accent" />
      </span>
    )
  return null
}

/** What kind of item it is if not a note, when it changed, and whether that has been saved. */
export default function Meta({ item }: { item: Item }) {
  const Icon = itemIcon(item)
  const label = itemLabel(item)
  return (
    <>
      {/* Nearly everything is a note, so only what isn't says what it is. */}
      {label !== 'Note' && (
        <>
          <Icon size={13} />
          <span>{label}</span>
          <span>·</span>
        </>
      )}
      <span title={`Created ${longDate(item.created_at)}`}>Updated {friendlyDate(item.updated_at)}</span>
      <SaveState id={item.id} />
      {item.source !== 'manual' && item.source !== 'upload' && (
        <span className="ml-1 rounded bg-raised px-1.5 py-0.5 text-[0.625rem] tracking-wide uppercase">
          {item.source === 'drive' ? 'Google Drive' : item.source === 'gmail' ? 'Email' : item.source}
        </span>
      )}
    </>
  )
}
