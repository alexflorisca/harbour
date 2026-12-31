import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type Item } from '../../api'
import { IN_DRIVE_TOO } from '../../lib/driveLinks'
import { showError } from '../../lib/showError'
import { dropFromTidy, refreshTidy } from '../../lib/tidy'
import { sayDone } from '../../lib/undo'

/** What can be done to an open item beyond editing it, each saying how it went and showing the result. */
export function useItemActions(id: string, refresh: () => void) {
  const qc = useQueryClient()

  const action = (fn: () => Promise<unknown>, done?: string) => async () => {
    try {
      await fn()
      if (done) toast.success(done)
      refresh()
      qc.invalidateQueries({ queryKey: ['item', id] })
    } catch (e) {
      showError(e)
    }
  }

  /** Moves it to the trash, and says whether it went. */
  const trash = async (item: Item) => {
    const shown = () => {
      refresh()
      for (const key of [['item', id], ['stats']]) qc.invalidateQueries({ queryKey: key })
    }
    try {
      await api.trash(id)
    } catch (e) {
      showError(e)
      return false
    }
    dropFromTidy(qc, [id])
    shown()
    const back = () => {
      shown()
      refreshTidy(qc)
    }
    sayDone('Moved to trash', () => api.restore(id), back, item.drive?.can_edit ? IN_DRIVE_TOO : undefined)
    return true
  }

  const layOut = (making: Promise<unknown>, loading: string, success: string) => {
    toast.promise(making, { loading, success, error: (e: Error) => e.message })
    making.then(
      () => {
        refresh()
        qc.invalidateQueries({ queryKey: ['item', id] })
      },
      () => {},
    )
  }

  const [summarising, setSummarising] = useState(false)
  const summarise = async () => {
    setSummarising(true)
    try {
      const updated = await api.summarise(id)
      qc.setQueryData<Item>(['item', id], (old) => old && { ...old, summary: updated.summary })
      refresh()
    } catch (e) {
      toast.error('Couldn’t summarise', { description: (e as Error).message })
    } finally {
      setSummarising(false)
    }
  }

  const addTask = (item: Item) =>
    api.addTask({ text: `Follow up: ${item.title}`, item_id: item.id }).then(() => {
      qc.invalidateQueries({ queryKey: ['tasks'] })
      toast.success('Added to your tasks')
    }, showError)

  return { action, trash, layOut, summarise, summarising, addTask }
}

export type ItemActions = ReturnType<typeof useItemActions>
