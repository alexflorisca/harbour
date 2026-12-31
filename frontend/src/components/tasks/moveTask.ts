import type { QueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type Task, type TaskList } from '../../api'
import { taskChanged } from '../../offline/changes'
import { showError } from '../../lib/showError'
import { refreshShown } from '../../lib/ticked'

const TOAST = 'moved'
let latest = 0

const sameName = (a: string | null, b: string | null) => a?.toLowerCase() === b?.toLowerCase()

/** Shows a task, and what is under it, on another list. */
function show(qc: QueryClient, task: Task, from: string | null, to: string | null) {
  const open = qc.getQueryData<Task[]>(['tasks', 'open', null]) ?? []
  const many = 1 + open.filter((t) => t.parent_id === task.id).length
  taskChanged(qc, task.id, { list: to })
  qc.setQueryData<TaskList[]>(['tasks', 'lists'], (lists) =>
    lists?.map((l) =>
      sameName(l.name, from) ? { ...l, open: Math.max(0, l.open - many) } : sameName(l.name, to) ? { ...l, open: l.open + many } : l,
    ),
  )
}

/** Puts a task on another list. It shows there at once, with a few seconds to take it back. */
export async function moveTask(qc: QueryClient, task: Task, to: string) {
  const me = ++latest
  const move = async (from: string | null, to: string | null) => {
    // An answer already on its way would put it back where it was.
    await qc.cancelQueries({ queryKey: ['tasks'] })
    show(qc, task, from, to)
    try {
      await api.updateTask(task.id, { list: to })
      return true
    } catch (e) {
      show(qc, task, to, from)
      if (me === latest) toast.dismiss(TOAST)
      showError(e)
      return false
    } finally {
      refreshShown(qc)
    }
  }
  const saving = move(task.list, to)
  // Sent after the move, never before it.
  const takeBack = async () => (await saving) && move(to, task.list)
  toast(`Moved to ${to}`, { id: TOAST, duration: 5000, action: { label: 'Undo', onClick: () => void takeBack() } })
  await saving
}
