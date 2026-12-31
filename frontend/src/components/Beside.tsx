import { useQueryClient } from '@tanstack/react-query'
import { createContext, useContext, useMemo, useRef, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api } from '../api'
import { showError } from '../lib/showError'

interface Choosing {
  /** Whether a tap takes something away rather than opening it. */
  choosing: boolean
  /** What this is all shown with, such as `task:…`. */
  about: string
  isGone: (key: string) => boolean
  take: (key: string) => void
}

const Context = createContext<Choosing | null>(null)

/** For something Harbour put beside what is open. Null where nothing can be taken away. */
export const useBeside = () => useContext(Context)

/**
 * What Harbour found to go with a task, an event or a person, with a way to say that some of it doesn't. That is
 * remembered on the server (unrelated.py), and holds from the other thing's side too. Rows that can be taken away have
 * `data-beside`; without any there is nothing to ask about.
 */
export function Beside({ about, children }: { about: string; children: ReactNode }) {
  const qc = useQueryClient()
  const [choosing, setChoosing] = useState(false)
  const [gone, setGone] = useState<ReadonlySet<string>>(new Set())
  // One at a time, so taking something away and undoing it can't arrive the other way round.
  const queue = useRef<Promise<unknown>>(Promise.resolve())
  const value = useMemo<Choosing>(() => {
    const send = (key: string, undo = false) => {
      const sent = queue.current.then(() => api.unrelated(about, key, undo))
      queue.current = sent.catch(() => undefined)
      return sent
    }
    const mark = (key: string, away: boolean) =>
      setGone((was) => {
        const now = new Set(was)
        if (away) now.add(key)
        else now.delete(key)
        return now
      })
    const refresh = () =>
      qc.invalidateQueries({
        predicate: ({ queryKey: [a, b, c] }) =>
          (a === 'tasks' && b === 'needs') ||
          (a === 'contacts' && b === 'person' && c !== undefined) ||
          (a === 'calendar' && b === 'event') ||
          (a === 'mail' && b === 'with-person'),
      })
    const putBack = (key: string) => {
      mark(key, false)
      send(key, true).then(refresh, showError)
    }
    return {
      choosing,
      about,
      isGone: (key) => gone.has(key),
      take: (key) => {
        mark(key, true)
        send(key).then(
          () => {
            void refresh()
            toast('Taken away. It won’t show here again.', { action: { label: 'Undo', onClick: () => putBack(key) } })
          },
          (e) => {
            mark(key, false)
            showError(e)
          },
        )
      },
    }
  }, [about, choosing, gone, qc])
  return (
    <Context value={value}>
      <div className="group/beside">
        {children}
        <p className="mt-4 hidden items-center gap-2 text-xs text-muted group-has-[[data-beside]]/beside:flex" aria-live="polite">
          {choosing && <span className="flex-1">Tap anything that doesn’t belong.</span>}
          <button
            onClick={() => setChoosing(!choosing)}
            className={choosing ? 'tap relative font-medium text-accent' : 'tap relative transition hover:text-ink'}
          >
            {choosing ? 'Done' : 'Something doesn’t belong?'}
          </button>
        </p>
      </div>
    </Context>
  )
}
