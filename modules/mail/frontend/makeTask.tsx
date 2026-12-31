import type { QueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api as app } from '@/api'
import { plural } from '@/lib/format'
import { tap } from '@/lib/haptics'
import { showError } from '@/lib/showError'
import { refreshShown } from '@/lib/ticked'
import { api } from './api'

/** The emails being read, so a second tap doesn't make the task twice. */
const reading = new Set<string>()

/**
 * Makes a task of what an email asks for, at a tap. It carries on if the email is closed meanwhile, and one notification
 * says how it's going, then what was made, with a way to take it back.
 */
export async function makeTask(qc: QueryClient, id: string) {
  if (reading.has(id)) return
  reading.add(id)
  const said = toast.loading('Reading the email…')
  try {
    const { task, under, private: kept } = await api.makeTask(id)
    tap()
    toast.success(<span className="line-clamp-2">Task created: {task.text}</span>, {
      id: said,
      duration: 6000,
      description: under
        ? `With ${plural(under, 'subtask')}`
        : kept
          ? 'It has a password or code in it, so the AI wasn’t shown it.'
          : undefined,
      action: { label: 'Undo', onClick: () => void app.deleteTask(task.id).then(() => refreshShown(qc), showError) },
    })
  } catch (e) {
    toast.dismiss(said)
    showError(e)
  } finally {
    reading.delete(id)
    // Even when it failed: the answer may be all that was lost.
    refreshShown(qc)
  }
}
