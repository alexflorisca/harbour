import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, type Capabilities, type Task, type VoiceAction } from '../../api'
import { showError } from '../../lib/showError'
import FoundTasks from '../FoundTasks'

const step = (text: string): VoiceAction => ({ type: 'task', text, due: null, time: null, repeat: null, list: null, priority: 0 })

/**
 * A task broken into steps. The AI suggests some, to check before any is added under the task. Without an AI, or with
 * nothing to suggest, `byHand` opens the box for typing them.
 */
export function useBreakDown(task: Task, byHand: () => void) {
  const qc = useQueryClient()
  const [thinking, setThinking] = useState(false)
  const [steps, setSteps] = useState<VoiceAction[] | null>(null)

  const breakDown = async () => {
    if (thinking) return
    if (!qc.getQueryData<Capabilities>(['capabilities'])?.ai) return byHand()
    setThinking(true)
    try {
      const { steps } = await api.taskSteps(task.id)
      if (steps.length) setSteps(steps.map(step))
      else byHand()
    } catch (e) {
      showError(e)
      byHand()
    } finally {
      setThinking(false)
    }
  }

  // One at a time, so they stay in order.
  const save = async (actions: VoiceAction[]) => {
    const failed: string[] = []
    for (const { text } of actions) {
      try {
        await api.addTask({ text: text.trim(), parent_id: task.id })
      } catch {
        failed.push(text.trim())
      }
    }
    return { made: actions.length - failed.length, failed }
  }

  const sheet = steps && (
    <FoundTasks
      title="Break it down"
      note={`Steps for “${task.text}”. Untick what you don’t want, or tap to edit.`}
      actions={steps}
      noun="step"
      save={save}
      onAdded={() => setSteps(null)}
      onClose={() => setSteps(null)}
    />
  )
  return { breakDown, thinking, sheet }
}
