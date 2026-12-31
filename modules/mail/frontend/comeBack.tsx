import { useQueryClient } from '@tanstack/react-query'
import { BellOff, Clock, Undo2 } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { showError } from '@/lib/showError'
import { api, type Nudge } from './api'
import { KEY } from './archive'
import { laterChoices, nudgeChoices, whenWords } from './when'
import { WhenMenu } from './WhenMenu'

/** Kept for later or not, and until when, if there's a day. */
export interface Kept {
  later: boolean
  until?: string | null
}

const TOAST = 'mail-comes-back'

/** Keeps a conversation for later, or changes when an email nobody answered comes back. Each has Undo. */
export function useComeBack() {
  const qc = useQueryClient()
  const refresh = () => qc.invalidateQueries({ queryKey: KEY })
  const run = async (save: () => Promise<void>, said: string, back?: () => Promise<void>) => {
    try {
      await save()
      const undo = back && { label: 'Undo', onClick: () => void back().then(refresh, showError) }
      toast(said, { id: TOAST, action: undo })
      return true
    } catch (e) {
      showError(e)
      return false
    } finally {
      void refresh()
    }
  }
  return {
    keep: (id: string, to: Kept, was: Kept) =>
      run(
        () => api.later(id, to.later, to.until),
        to.until ? `Comes back ${whenWords(to.until)}` : to.later ? 'Kept to reply later' : 'Taken out of Reply later',
        () => api.later(id, was.later, was.until),
      ),
    nudge: (id: string, at: string, was?: Nudge | null) =>
      run(
        () => api.nudge(id, at),
        `Comes back ${whenWords(at)} if nobody replies`,
        () => api.nudge(id, was ? was.at : null),
      ),
    putAway: (id: string) =>
      run(
        () => api.nudge(id, null),
        'Reminder put away',
        () => api.restoreNudge(id),
      ),
  }
}

/** The menu for Reply later, opened by calling `open` with what to show it by. */
export function useLaterMenu(id: string, was: Kept, onKept?: () => void) {
  const { keep } = useComeBack()
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const pick = async (to: Kept) => {
    if ((await keep(id, to, was)) && to.later) onKept?.()
  }
  const menu: ReactNode = anchor && (
    <WhenMenu
      label="Reply later"
      anchor={anchor}
      choices={laterChoices()}
      onPick={(until) => void pick({ later: true, until })}
      onClose={() => setAnchor(null)}
      more={[
        ...(!was.later || was.until
          ? [{ icon: <Clock size={15} />, label: 'No day, keep it at the top', onClick: () => void pick({ later: true }) }]
          : []),
        ...(was.later ? [{ icon: <Undo2 size={15} />, label: 'Not later', onClick: () => void pick({ later: false }) }] : []),
      ]}
    />
  )
  return { menu, open: (by: HTMLElement) => setAnchor(by) }
}

/** The menu for being reminded when nobody replies. `now` is the day already picked, if any. */
export function useNudgeMenu({ now, onPick, onClear }: { now?: string | null; onPick: (at: string) => void; onClear: () => void }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const menu: ReactNode = anchor && (
    <WhenMenu
      label="Remind me if nobody replies"
      anchor={anchor}
      choices={nudgeChoices()}
      onPick={onPick}
      onClose={() => setAnchor(null)}
      more={now ? [{ icon: <BellOff size={15} />, label: 'Don’t remind me', onClick: onClear }] : []}
    />
  )
  return { menu, open: (by: HTMLElement) => setAnchor(by) }
}
