import { toast } from 'sonner'
import { showError } from './showError'

/**
 * Says what was done, with a way to take it back. For anything that goes at a single tap: `undo` puts it back, then
 * `after` shows it again.
 */
export function sayDone(said: string, undo: () => Promise<unknown>, after: () => void, description?: string) {
  toast(said, { description, action: { label: 'Undo', onClick: () => void undo().then(after, showError) } })
}
