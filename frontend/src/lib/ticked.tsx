import type { QueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { DriveText } from '../components/DriveText'
import { showError } from './showError'

const TOAST = 'ticked'
/** Everywhere a task or reminder shows. */
const SHOWN_IN = ['tasks', 'stats', 'brief', 'reminders', 'calendar']
/** Fetches again whatever shows a task or reminder that was changed. */
export const refreshShown = (qc: QueryClient) => {
  for (const key of SHOWN_IN) void qc.invalidateQueries({ queryKey: [key] })
}
let latest = 0

/**
 * Says a task or reminder was ticked off, with a few seconds to take it back. One notification, for the latest tick:
 * the others are still in Completed.
 *
 * `saving` is the tick on its way, and `undo` the request that takes it back. `onUndo` runs at the tap, for a row to
 * show itself open again.
 */
export function sayTicked(
  qc: QueryClient,
  { text, saving, undo, onUndo }: { text: string; saving: Promise<unknown>; undo: () => Promise<unknown>; onUndo: () => void },
) {
  const me = ++latest
  const saved = saving.then(
    () => true,
    () => {
      // Whoever ticked it says what went wrong.
      if (me === latest) toast.dismiss(TOAST)
      return false
    },
  )
  const takeBack = async () => {
    onUndo()
    // Sent after the tick, never before it.
    if (!(await saved)) return
    try {
      await undo()
    } catch (e) {
      showError(e)
    }
    refreshShown(qc)
  }
  toast(
    <span className="line-clamp-2">
      Done: <DriveText text={text} />
    </span>,
    { id: TOAST, duration: 5000, action: { label: 'Undo', onClick: () => void takeBack() } },
  )
}
