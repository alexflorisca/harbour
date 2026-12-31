import type { QueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { ApiError } from '@/api'
import { api } from './api'
import { KEY } from './archive'
import { showError } from '@/lib/showError'

export const DRAFTS = [...KEY, 'drafts']

// The server holds an email for 10 seconds; Undo goes a little before, so a late tap still works.
const UNDO_MS = 8000
const LOOK_MS = 3000
const LOOKS = 40

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/** After Send: one notification that offers Undo, then says it went, or why it didn't. `reopen` opens the draft again. */
export async function followSending(qc: QueryClient, id: string, to: string, reopen: (id: string) => void) {
  const key = `mail-send-${id}`
  let undone = false
  const undo = async () => {
    undone = true
    try {
      await api.restoreDraft(id)
      toast('Not sent', { id: key, action: undefined, duration: 4000 })
      qc.invalidateQueries({ queryKey: KEY })
      reopen(id)
    } catch (e) {
      const gone = e instanceof ApiError && (e.status === 404 || e.status === 409)
      toast(gone ? 'Too late to undo, it has been sent' : `Couldn’t undo. ${(e as Error).message}`, { id: key, action: undefined, duration: 4000 })
    }
  }
  toast(`Sending to ${to}`, { id: key, duration: Infinity, action: { label: 'Undo', onClick: undo } })
  await wait(UNDO_MS)
  if (undone) return
  toast(`Sending to ${to}`, { id: key, duration: Infinity, action: undefined })
  for (let i = 0; i < LOOKS; i++) {
    await wait(LOOK_MS)
    try {
      const d = await api.draft(id)
      if (d.status === 'waiting' || d.status === 'sending') continue
      qc.invalidateQueries({ queryKey: KEY })
      if (d.status !== 'failed') return void toast.dismiss(key)
      return void toast.error(`Not sent to ${to}`, {
        id: key,
        description: d.error,
        duration: Infinity,
        action: { label: 'Open', onClick: () => reopen(id) },
      })
    } catch (e) {
      // The draft is gone once the email has left.
      if (!(e instanceof ApiError && e.status === 404)) continue
      toast(`Sent to ${to}`, { id: key, action: undefined, duration: 4000 })
      return void qc.invalidateQueries({ queryKey: KEY })
    }
  }
  toast(`Still sending to ${to}`, { id: key, action: undefined, description: 'It’s under Drafts if it couldn’t be sent.', duration: 6000 })
}

/** Discard a draft, with Undo. */
export async function discard(qc: QueryClient, id: string) {
  const refresh = () => qc.invalidateQueries({ queryKey: DRAFTS })
  try {
    await api.discardDraft(id)
    toast('Draft discarded', {
      action: { label: 'Undo', onClick: () => api.restoreDraft(id).then(refresh, showError) },
    })
  } catch (e) {
    showError(e)
  }
  refresh()
}

/** Says so when the moment picked went by while the email was being written. */
export function nudgeGone(at: string | null): boolean {
  if (!at || new Date(at) > new Date()) return false
  toast.error('The reminder’s time has gone. Pick a later one, or take it off.')
  return true
}
