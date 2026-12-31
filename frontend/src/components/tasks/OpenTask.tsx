import { useQuery } from '@tanstack/react-query'
import { api } from '../../api'
import { subtasksOf } from '../../lib/tasks'
import Loading from '../Loading'
import Sheet from '../Sheet'
import SheetHeader from '../SheetHeader'
import { TaskSheet } from './TaskSheet'

/** A task over whatever page it was tapped on. */
export function OpenTask({ id, onClose }: { id: string; onClose: () => void }) {
  const open = useQuery({ queryKey: ['tasks', 'open', null], queryFn: () => api.tasks(false) })
  const done = useQuery({ queryKey: ['tasks', 'done', null], queryFn: () => api.tasks(true) })
  const task = [...(open.data ?? []), ...(done.data ?? [])].find((t) => t.id === id)
  if (task) return <TaskSheet task={task} subtasks={subtasksOf(id, open.data)} onClose={onClose} />
  // One added since the list was last fetched arrives with it.
  const looking = [open, done].find((q) => q.data === undefined || q.isFetching)
  return (
    <Sheet label="Task" onClose={onClose} size="lg">
      <SheetHeader title={looking?.isError ? 'Task' : looking ? 'Opening…' : 'This task isn’t here'} onClose={onClose} />
      {looking ? <Loading query={looking} what="this task" rows={2} lines={1} /> : <p className="mt-1 text-sm text-muted">It may have been deleted.</p>}
    </Sheet>
  )
}
