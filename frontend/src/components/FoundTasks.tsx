import { useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { format } from 'date-fns'
import { CalendarPlus, Loader2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api, type MadeFrom, type VoiceAction } from '../api'
import { plural } from '../lib/format'
import { tap } from '../lib/haptics'
import { showError } from '../lib/showError'
import { whenLabel } from '../lib/tasks'
import { useLatest } from '../lib/useLatest'
import type { EventDraft } from '../module'
import { useModules } from '../modules'
import DatePicker from './DatePicker'
import Sheet from './Sheet'

type FoundTask = Extract<VoiceAction, { type: 'task' }> & {
  /** Ticked to begin with, unless this is false. */
  keep?: boolean
}

/** How many were added, and the words of those that weren't. */
interface Saved {
  made: number
  failed: string[]
}

async function saveTasks(actions: VoiceAction[]): Promise<Saved> {
  const { tasks, failed = [] } = await api.voiceApply(actions)
  return { made: tasks.length, failed }
}

const ready = (actions: VoiceAction[]) =>
  actions.filter((a): a is FoundTask => a.type === 'task').map((a) => ({ ...a, keep: a.keep ?? true }))

/** The tasks found on a page or in an email, ticked, to add in one tap. Any can be reworded, given a day or left out first. */
export default function FoundTasks({
  title,
  picture,
  actions,
  reading,
  note,
  from,
  events,
  cancel = 'Cancel',
  noun = 'task',
  save = saveTasks,
  onAdded,
  onClose,
}: {
  title: string
  /** The page itself, to check the reading against. */
  picture?: string
  /** May change while it's `reading`: the list follows until something in it is changed by hand. */
  actions: VoiceAction[]
  /** Still looking for the tasks; what it's doing, in words. */
  reading?: string | false
  /** Said under the heading in place of how to use the list. */
  note?: string
  /** What the tasks are made from, which each then links back to. */
  from?: MadeFrom
  /** Offers each as an event instead, linked back to this. `onAdded` hears which one was. */
  events?: { source: { title: string; link: string }; onAdded: (action: VoiceAction) => void }
  /** What not adding them is called. */
  cancel?: string
  /** What they are, in words: a step of another task, say. */
  noun?: string
  /** Adds them some other way than as tasks of their own. */
  save?: (actions: VoiceAction[]) => Promise<Saved>
  onAdded: (count: number) => void
  onClose: () => void
}) {
  const qc = useQueryClient()
  const NewEvent = useModules().modules.find((m) => m.NewEvent)?.NewEvent
  const [tasks, setTasks] = useState(() => ready(actions))
  const [shown, setShown] = useState(actions)
  const [byHand, setByHand] = useState(false)
  if (actions !== shown) {
    setShown(actions)
    if (!byHand) setTasks(ready(actions))
  }
  const [noPicture, setNoPicture] = useState(false)
  const [saving, setSaving] = useState(false)
  const [dating, setDating] = useState<{ i: number; anchor: HTMLElement } | null>(null)
  const [event, setEvent] = useState<{ i: number; draft: EventDraft } | null>(null)
  const chosen = tasks.filter((t) => t.keep && t.text.trim())
  const change = (i: number, to: Partial<(typeof tasks)[number]>) => {
    setByHand(true)
    setTasks((all) => all.map((t, j) => (j === i ? { ...t, ...to } : t)))
  }

  const add = async () => {
    setSaving(true)
    setByHand(true)
    try {
      const { made, failed } = await save(chosen.map(({ keep: _, ...t }) => ({ ...t, ...from })))
      qc.invalidateQueries({ queryKey: ['tasks'] })
      qc.invalidateQueries({ queryKey: ['stats'] })
      if (made) tap()
      if (!failed.length) return onAdded(made)
      // Only the ones that didn't save stay, so adding again can't add the others twice.
      setTasks((all) => all.filter((t) => t.keep && failed.includes(t.text.trim())))
      toast.error(`Couldn’t add ${plural(failed.length, noun)}`, { description: 'Still here to try again.' })
    } catch (e) {
      showError(e)
    } finally {
      setSaving(false)
    }
  }

  const madeEvent = (i: number) => {
    events?.onAdded(tasks[i])
    setByHand(true)
    setTasks((all) => all.filter((_, j) => j !== i))
  }
  // Every one became an event.
  const close = useLatest(onClose)
  const nothingLeft = !tasks.length && !event
  useEffect(() => {
    if (nothingLeft) close.current()
  }, [nothingLeft, close])

  return (
    // Closing would lose what was read and reworded, so a slip of the finger can't.
    <Sheet label={title} onClose={() => !event && !dating && onClose()} swipeToClose={false}>
      <div className="flex items-center gap-4">
        {picture && !noPicture && (
          <img
            src={picture}
            alt=""
            onError={() => setNoPicture(true)}
            className="h-24 w-18 shrink-0 -rotate-2 rounded-lg bg-raised object-cover object-top shadow-lift"
          />
        )}
        <div>
          <h2 className="section-title">{title}</h2>
          <p className="mt-0.5 text-[0.8125rem] text-muted" aria-live="polite">
            {(!byHand && reading) || note || (tasks.length > 1 ? 'Untick what you don’t want, or tap to edit.' : 'Tap to edit it first.')}
          </p>
        </div>
      </div>
      <ul className="mt-3 min-h-0 flex-1 divide-y divide-line/60 overflow-y-auto">
        {tasks.map((t, i) => (
          <li key={i} className="flex items-start gap-3 py-1.5">
            <input
              type="checkbox"
              checked={t.keep}
              onChange={(e) => change(i, { keep: e.target.checked })}
              className="tap relative mt-1.5 size-4.5 shrink-0"
              aria-label={`Add “${t.text}”`}
            />
            <div className="min-w-0 flex-1">
              <textarea
                value={t.text}
                rows={1}
                onChange={(e) => change(i, { text: e.target.value.replace(/\n/g, ' ') })}
                aria-label="Edit"
                className={clsx(
                  'field-sizing-content block w-full resize-none rounded-lg bg-transparent py-1 text-[0.9375rem] leading-snug outline-none focus:bg-raised focus:px-2',
                  !t.keep && 'text-faint line-through',
                )}
              />
              {/* Never shown by a tap on the row: it would move the rest from under the finger. */}
              {(t.due || t.list || from) && (
                <div className="flex flex-wrap items-center gap-x-3 pb-0.5 text-[0.8125rem] text-muted">
                  <button
                    onClick={(e) => setDating(dating ? null : { i, anchor: e.currentTarget })}
                    aria-label={t.due ? `Due ${whenLabel(t)}` : undefined}
                    className="tap relative hover:text-ink"
                  >
                    {whenLabel(t) || 'Add a date'}
                  </button>
                  {t.list && <span className="truncate">#{t.list}</span>}
                  {events && NewEvent && (
                    <button
                      onClick={() =>
                        setEvent({ i, draft: { title: t.text.trim(), day: t.due ?? format(new Date(), 'yyyy-MM-dd'), at: t.time ?? null } })
                      }
                      className="tap relative flex items-center gap-1 hover:text-ink"
                    >
                      <CalendarPlus size={13} /> Make it an event
                    </button>
                  )}
                </div>
              )}
            </div>
          </li>
        ))}
      </ul>
      <button
        onClick={add}
        disabled={!chosen.length || saving}
        className="press mt-4 flex shrink-0 items-center justify-center gap-2 rounded-full btn-accent bg-accent py-3 text-[0.9375rem] font-medium text-white disabled:opacity-40"
      >
        {saving && <Loader2 size={15} className="animate-spin" />}
        Add {plural(chosen.length, noun)}
      </button>
      <button onClick={onClose} className="press mt-1 shrink-0 rounded-full py-2.5 text-sm font-medium text-muted hover:text-ink">
        {cancel}
      </button>
      {dating && (
        <DatePicker
          anchor={dating.anchor}
          value={tasks[dating.i]?.due ?? ''}
          clearLabel={tasks[dating.i]?.due ? 'No date' : undefined}
          onPick={(due) => {
            // A time is on a day, so it goes with it.
            change(dating.i, due ? { due } : { due: null, time: null })
            setDating(null)
          }}
          onClose={() => setDating(null)}
        />
      )}
      {event && events && NewEvent && (
        <NewEvent draft={event.draft} source={events.source} onClose={() => setEvent(null)} onAdded={() => madeEvent(event.i)} />
      )}
    </Sheet>
  )
}
