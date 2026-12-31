import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type Task } from '../../api'
import { showError } from '../../lib/showError'
import { refreshShown, sayTicked } from '../../lib/ticked'
import type { Change, Changes } from './choices'
import { comeBack, leave, saved, useGone } from './gone'

/** What can be done to a task, in its row and once it's opened. */
export function useTask(task: Task, subtasks?: Task[]) {
  const qc = useQueryClient()
  // It can be open over any page, so the calendar and Home follow too.
  const refresh = () => refreshShown(qc)
  const failed = (e: Error) => {
    comeBack(task)
    toast.error('Couldn’t update the task', { description: e.message })
  }
  const update = useMutation({
    mutationFn: (changes: Changes) => api.updateTask(task.id, changes),
    onSuccess: refresh,
    onError: failed,
  })
  const tick = useMutation({ mutationFn: () => api.tickTask(task.id, task.due), onSuccess: refresh, onError: failed })
  const gone = useGone().isGone(task)
  const ticked = gone ? !task.done : task.done
  const toggle = () => {
    // A second tap before it's saved would skip a repeating task's next date.
    if (gone) return
    leave(task)
    const saving = task.done ? update.mutateAsync({ done: false }) : tick.mutateAsync()
    // A failure is dealt with by the mutation itself.
    saving.then(() => saved(task)).catch(() => {})
    if (!task.done) sayTicked(qc, { text: task.text, saving, undo: () => api.untickTask(task.id, task.due), onUndo: () => comeBack(task) })
  }
  const change: Change = (changes) => update.mutate(changes)
  const remove = useMutation({ mutationFn: () => api.deleteTask(task.id), onSuccess: refresh })
  // Deleting a task takes its subtasks with it, so they come back with it too.
  const restore = async () => {
    const again = ({ text, due, time, repeat, list, priority }: Task) => ({ text, due, time, repeat, list, priority })
    const { id } = await api.addTask({
      ...again(task),
      item_id: task.item_id,
      link: task.link,
      link_title: task.link_title,
      parent_id: task.parent_id,
    })
    for (const s of subtasks ?? []) await api.addTask({ ...again(s), parent_id: id })
    if (task.done) await api.updateTask(id, { done: true })
  }
  // Not with the options of `mutate`, which are dropped once the row or the sheet has gone, and Undo with them.
  const drop = (said: string) =>
    remove
      .mutateAsync()
      .then(() => void toast(said, { action: { label: 'Undo', onClick: () => restore().then(refresh, showError) } }), showError)
  const addSub = useMutation({
    mutationFn: (text: string) => api.addTask({ text, parent_id: task.id, quick: true }),
    onSuccess: refresh,
    onError: showError,
  })

  return { update, change, gone, ticked, toggle, drop, addSub }
}
