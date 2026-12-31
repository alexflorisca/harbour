import { useQueryClient } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api, fileThumbUrl, type Item } from '../../api'
import { plural } from '../../lib/format'
import { showError } from '../../lib/showError'
import { forgetThingsToDo, useThingsToDo } from '../../lib/thingsToDo'
import { dropFromTidy } from '../../lib/tidy'
import { takesText } from '../../lib/useKeydown'
import FoundTasks from '../FoundTasks'

/** A list found this long ago is still news; later, the line on the note is enough. */
const NEWS_MS = 5000

/**
 * What was found to do on a page just added. A to-do list opens as its tasks, ready to add, and the page goes to the
 * trash once they are; on any other page there's a line offering them, and nothing is added until it's asked for.
 */
export default function ThingsToDo({ item }: { item: Item }) {
  const found = useThingsToDo(item.id)
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const offered = useRef(false)

  useEffect(() => {
    if (!found || offered.current) return
    offered.current = true
    // Never over something being typed, or on a note come back to later.
    if (found.kind === 'list' && Date.now() - found.at < NEWS_MS && !takesText(document.activeElement)) setOpen(true)
  }, [found])

  if (!found) return null
  const isList = found.kind === 'list'
  const dismiss = () => forgetThingsToDo(item.id)
  const count = found.actions.length

  const added = async (made: number) => {
    dismiss()
    if (!isList) return void toast.success(`Added ${plural(made, 'task')}`)
    navigate('/tasks', { replace: true })
    try {
      await api.trash(item.id)
      dropFromTidy(qc, [item.id])
      qc.invalidateQueries({ queryKey: ['items'] })
      qc.invalidateQueries({ queryKey: ['stats'] })
      toast.success(`Added ${plural(made, 'task')}`, {
        action: {
          label: 'Keep the page too',
          onClick: () =>
            void api
              .restore(item.id)
              .then(() => {
                qc.invalidateQueries({ queryKey: ['items'] })
                qc.invalidateQueries({ queryKey: ['item', item.id] })
                navigate(`/?item=${item.id}`)
              })
              .catch(showError),
        },
      })
    } catch (e) {
      showError(e)
    }
  }

  return (
    <>
      <div className="mt-5 flex animate-enter items-center gap-1 rounded-xl bg-accent-soft py-2 pr-1.5 pl-4 text-sm">
        <span className="min-w-0 flex-1">{count === 1 ? 'One thing to do on this page' : `${count} things to do on this page`}</span>
        <button onClick={() => setOpen(true)} className="btn-fix">
          Add
        </button>
        <button
          onClick={dismiss}
          aria-label="Don’t add them"
          className="press grid size-8 place-items-center rounded-full text-muted hover:text-ink"
        >
          <X size={15} />
        </button>
      </div>
      {open && (
        <FoundTasks
          title={isList ? 'This looks like a to-do list' : 'Things to do on this page'}
          picture={item.files[0] && fileThumbUrl(item.files[0].id)}
          actions={found.actions}
          cancel={isList ? 'Keep it as a note instead' : 'Cancel'}
          onAdded={added}
          onClose={() => {
            setOpen(false)
            if (isList) dismiss()
          }}
        />
      )}
    </>
  )
}
