import { Action, ActionPanel, Form, useNavigation } from '@raycast/api'
import { useCachedPromise } from '@raycast/utils'
import { api, during } from '../lib/harbour'
import type { Task } from '../lib/types'
import { isoDay } from '../lib/words'

export function EditTask({ task, onSaved }: { task: Task; onSaved: () => void }) {
  const { pop } = useNavigation()
  const { data: lists } = useCachedPromise(api.lists)
  const names = [...new Set([...(task.list ? [task.list] : []), ...(lists ?? []).map((l) => l.name)])]
  const time = (d: Date) => `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`

  const save = async (v: { text: string; due: Date | null; list?: string }) => {
    const changes: Partial<Task> = {}
    if (v.text.trim() && v.text.trim() !== task.text) changes.text = v.text.trim()
    const due = v.due ? isoDay(v.due) : null
    const at = v.due && !Action.PickDate.isFullDay(v.due) ? time(v.due) : null
    if (due !== task.due) changes.due = due
    if (at !== task.time) changes.time = at
    if (v.list !== undefined && (v.list || null) !== task.list) changes.list = v.list || null
    // Only what was changed is sent, so a change made elsewhere meanwhile stays.
    if (!Object.keys(changes).length) return pop()
    if (await during('Saving', 'Saved', () => api.changeTask(task.id, changes))) {
      onSaved()
      pop()
    }
  }

  return (
    <Form
      navigationTitle="Edit Task"
      actions={
        <ActionPanel>
          <Action.SubmitForm title="Save" onSubmit={save} />
        </ActionPanel>
      }
    >
      <Form.TextField id="text" title="Task" defaultValue={task.text} />
      <Form.DatePicker id="due" title="When" defaultValue={task.due ? new Date(`${task.due}T${task.time ?? '00:00'}:00`) : null} />
      {!task.shared_by && (
        <Form.Dropdown id="list" title="List" defaultValue={task.list ?? ''}>
          <Form.Dropdown.Item value="" title="No list" />
          {names.map((n) => (
            <Form.Dropdown.Item key={n} value={n} title={n} />
          ))}
        </Form.Dropdown>
      )}
    </Form>
  )
}
