import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ListChecks } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type ActionItem, type Item } from '../../api'
import { plural } from '../../lib/format'
import { showError } from '../../lib/showError'
import FoundTasks from '../FoundTasks'

/** What was agreed in a meeting, offered as tasks or events until it has been gone through once. Nothing is added
 * until it's asked for. */
export default function ActionItems({ item }: { item: Item }) {
  const qc = useQueryClient()
  const key = ['meetings', 'to-do', item.id]
  // Read again when the note changes: its tick boxes are what's offered.
  const found = useQuery({ queryKey: [...key, item.updated_at], queryFn: () => api.meetingToDo(item.id), placeholderData: (was) => was })
  const [open, setOpen] = useState<ActionItem[] | null>(null)
  const actions = found.data?.actions ?? []

  const dealtWith = async (keys: string[]) => {
    try {
      await api.meetingDealtWith(item.id, keys)
      await qc.invalidateQueries({ queryKey: key })
    } catch (e) {
      showError(e)
    }
  }

  if (!open && !actions.length) return null
  return (
    <>
      {actions.length > 0 && (
        <button onClick={() => setOpen(actions)} className="btn-soft mt-4 animate-enter">
          <ListChecks size={14} /> Add {plural(actions.length, 'action item')} to your tasks
        </button>
      )}
      {open && (
        <FoundTasks
          title="From this meeting"
          actions={open}
          from={{ item_id: item.id }}
          events={{
            source: { title: item.title || 'Meeting', link: `/?item=${item.id}` },
            onAdded: (a) => void dealtWith([(a as ActionItem).key]),
          }}
          onAdded={(made) => {
            toast.success(`Added ${plural(made, 'task')}`)
            setOpen(null)
            void dealtWith(open.map((a) => a.key))
          }}
          onClose={() => setOpen(null)}
        />
      )}
    </>
  )
}
