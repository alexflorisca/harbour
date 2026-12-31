import { CheckCircle2, Loader2, NotebookPen, Sparkle } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { useNavigate } from 'react-router-dom'
import { api, type Capabilities, type Heard as HeardSoFar, type VoiceAction } from '../api'
import { whenLabel } from '../lib/tasks'
import ActionReview, { Sheet } from './ActionReview'
import Recorder from './Recorder'
import { useListening } from './recorder/useListening'

type Stage = { name: 'recording' } | { name: 'thinking' } | { name: 'review'; heard: HeardSoFar }

/** Speak, then check what Harbour made of it before it is saved: tasks, notes, a journal entry and so on. */
export default function VoiceCommand({ onClose }: { onClose: () => void }) {
  const [stage, setStage] = useState<Stage>({ name: 'recording' })
  const { live, progress, finish } = useListening()

  const qc = useQueryClient()
  const navigate = useNavigate()

  const plan = async (file: File) => {
    setStage({ name: 'thinking' })
    try {
      const res = await finish(file).catch(() => api.voicePlanAudio(file))
      if (res.question && qc.getQueryData<Capabilities>(['capabilities'])?.ask) {
        onClose()
        navigate('/ask', { state: { q: res.text } })
        return
      }
      if (!res.actions.length) {
        toast.error('Couldn’t find anything to add in that', { description: res.text || 'Nothing was heard.' })
        onClose()
        return
      }
      setStage({ name: 'review', heard: res })
    } catch (e) {
      toast.error('Couldn’t work out the command', { description: (e as Error).message })
      onClose()
    }
  }

  useEffect(() => {
    // In case the server's models were unloaded or it just restarted.
    api.voiceWarm().catch(() => undefined)
  }, [])

  if (stage.name === 'recording') {
    return (
      <Recorder
        onClose={(kept) => !kept && onClose()}
        onSave={plan}
        onProgress={progress}
        saveLabel="Done"
        hint="Say “remind me to…”, “add… to my garden note” or “journal entry…”, ask a question, or just talk. Take your time: it listens until you tap Done."
      >
        <Heard {...live} />
      </Recorder>
    )
  }

  if (stage.name === 'review') {
    return (
      <ActionReview
        label="Speak"
        source={`“${stage.heard.text}”`}
        initial={stage.heard.actions}
        kinds={stage.heard.kinds}
        notes={stage.heard.notes}
        onClose={onClose}
      />
    )
  }

  return (
    <Sheet label="Speak" onClose={onClose} swipeToClose={false}>
      <div className="flex items-center justify-center gap-2 py-6 text-sm text-muted">
        <Loader2 size={16} className="animate-spin" /> Working it out…
      </div>
      <Heard {...live} />
    </Sheet>
  )
}

/** What has been heard so far, and the actions already found in it. */
function Heard({ text, actions, planning }: { text: string; actions: VoiceAction[]; planning?: boolean }) {
  if (!text && !actions.length) return null
  return (
    <div className="mt-4 text-left">
      {/* The latest words matter most, so a long transcript shows its end. */}
      {text && <p className="text-xs text-muted italic">“{text.length > 160 ? `…${text.slice(-160)}` : text}”</p>}
      {actions.length > 0 && (
        <ul className="mt-2 space-y-1">
          {actions.map((a, i) => (
            <li key={i} className="flex items-center gap-2 rounded-lg bg-raised/60 px-3 py-1.5 text-sm">
              {a.type === 'note' ? (
                <NotebookPen size={13} className="shrink-0 text-accent" />
              ) : a.type === 'task' ? (
                <CheckCircle2 size={13} className="shrink-0 text-accent" />
              ) : (
                <Sparkle size={13} className="shrink-0 text-accent" />
              )}
              <span className="min-w-0 flex-1 truncate">{a.text}</span>
              {a.type === 'task' && a.due && <span className="shrink-0 text-xs text-muted">{whenLabel(a)}</span>}
              {a.type === 'note' && a.into && <span className="max-w-[45%] truncate text-xs text-muted">Add to “{a.into.title}”</span>}
              {a.type === 'module' && <span className="shrink-0 text-xs text-muted">{a.detail ?? a.label}</span>}
              {a.type === 'task' && a.list && <span className="shrink-0 text-xs text-muted">#{a.list}</span>}
            </li>
          ))}
        </ul>
      )}
      {planning && (
        <div className="mt-1 flex items-center gap-2 px-3 py-1.5 text-sm text-muted">
          <Loader2 size={13} className="shrink-0 animate-spin" /> Working it out…
        </div>
      )}
    </div>
  )
}
