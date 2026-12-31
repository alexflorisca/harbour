import { Loader2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api, type VoiceAction } from '../api'
import FoundTasks from './FoundTasks'
import Sheet from './Sheet'
import { plural } from '../lib/format'

/** Read a handwritten to-do list, then check the tasks found on it before they are saved. */
export default function ScanTasks({ file, onClose }: { file: File; onClose: () => void }) {
  const [found, setFound] = useState<{ text: string; actions: VoiceAction[] } | null>(null)
  const [picture, setPicture] = useState<string>()
  // A PDF from the document scanner has no picture to show before it's kept.
  useEffect(() => {
    if (!file.type.startsWith('image/')) return
    const url = URL.createObjectURL(file)
    setPicture(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  useEffect(() => {
    let live = true
    api
      .scanTasks(file)
      .then((res) => {
        if (!live) return
        if (!res.actions.length) {
          toast.error('Couldn’t find any tasks on that page', {
            description: res.text ? 'Everything on it looks done, or isn’t a task.' : 'Nothing could be read. Try a sharper, closer photo.',
          })
          onClose()
        } else setFound(res)
      })
      .catch((e) => {
        if (!live) return
        toast.error('Couldn’t read the list', { description: (e as Error).message })
        onClose()
      })
    return () => {
      live = false
    }
  }, [file]) // eslint-disable-line react-hooks/exhaustive-deps

  if (found) {
    return (
      <FoundTasks
        title="Tasks on your list"
        picture={picture}
        actions={found.actions}
        onAdded={(n) => {
          toast.success(`Added ${plural(n, 'task')}`)
          onClose()
        }}
        onClose={onClose}
      />
    )
  }
  return (
    <Sheet label="Reading your list" onClose={onClose} swipeToClose={false}>
      <div className="flex items-center justify-center gap-2 py-6 text-sm text-muted">
        <Loader2 size={16} className="animate-spin" /> Reading your list…
      </div>
    </Sheet>
  )
}
