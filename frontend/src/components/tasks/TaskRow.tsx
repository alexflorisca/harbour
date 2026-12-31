import clsx from 'clsx'
import { Swipe, snoozeDates } from '../Swipe'
import { Check, CornerDownRight, Mail, Plus, Trash2 } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import type { Task } from '../../api'
import { daysUntil, sinceLabel } from '../../lib/tasks'
import { itemIcon } from '../../lib/format'
import { openInside, openLink } from '../../lib/openLink'
import { leaveRow, row } from '../../lib/rows'
import { hasLinks } from '../TextLinks'
import { TaskLinks } from '../TaskText'
import { format } from 'date-fns'
import { DueDate, PriorityChoice, RepeatChoice, TimeChoice, Waits, WAITS, WAITS_ICON } from './choices'
import { keepsStill, TaskQuestion } from './TaskQuestion'
import { useBreakDown } from './BreakDown'
import { useOpenTask } from './useOpenTask'
import { useTask } from './useTask'
import { TaskAsks, WaitChoice } from './Waiting'

export const PRIORITY_RING = ['border-faint', 'border-accent border-2', 'border-accent/75 border-2', 'border-accent/75']
const WORDS = 'block w-full min-w-0 text-left text-[0.9375rem] break-words md:w-auto md:text-sm'

export function TaskRow({
  task,
  showList,
  dated,
  toBuy,
  subtasks,
  isSubtask,
  old,
}: {
  task: Task
  showList?: boolean
  /** The heading above already says when it's due, so the row doesn't repeat it. */
  dated?: boolean
  /** Something on the shopping list: what isn't set stays off the row, as things to buy hardly ever need a time or a priority. */
  toBuy?: boolean
  subtasks?: Task[]
  isSubtask?: boolean
  /** When it was added, on the day to ask whether an old task is still wanted. */
  old?: string
}) {
  const { id: opened, open: openTask } = useOpenTask()
  const focused = opened === task.id
  const rowRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (focused) rowRef.current?.scrollIntoView({ block: 'center' })
  }, [focused])
  const words = useId()
  const [addingSub, setAddingSub] = useState(false)
  const open = () => openTask(task.id)
  const linked = !!task.mentions?.length || hasLinks(task.text)
  const { update, gone, ticked, toggle, change, drop, addSub } = useTask(task, subtasks)
  // Three days carried over is long enough to ask once whether it still belongs on the list.
  const stale = !task.done && !task.asks && !task.waiting && !isSubtask && !!task.due && daysUntil(task.due) <= -3
  const byKey = {
    x: () => {
      leaveRow()
      toggle()
    },
  }
  const { breakDown, thinking, sheet } = useBreakDown(task, () => setAddingSub(true))

  if (gone) return null

  return (
    <>
      <Swipe
        onTick={toggle}
        snooze={
          ticked
            ? undefined
            : [
                { label: 'Tomorrow', onClick: () => update.mutate({ due: snoozeDates().tomorrow }) },
                { label: 'Next week', onClick: () => update.mutate({ due: snoozeDates().nextWeek }) },
              ]
        }
        wrapperClassName={clsx(isSubtask && 'ml-7')}
        className={clsx(
          'group flex items-start gap-3 rounded-lg px-2 py-2 hover:bg-raised/60',
          focused && 'bg-accent/10 ring-1 ring-accent/30',
        )}
      >
        <button
          onClick={toggle}
          aria-describedby={words}
          aria-label={ticked ? 'Mark not done' : `Mark done${task.priority ? `, priority ${task.priority}` : ''}`}
          className={clsx(
            'tap relative mt-0.5 grid size-[18px] shrink-0 place-items-center rounded-full border transition',
            ticked ? 'border-accent bg-accent text-white' : clsx(PRIORITY_RING[task.priority] ?? 'border-faint', 'hover:border-accent'),
          )}
        >
          {ticked && <Check size={12} strokeWidth={3} />}
        </button>
        <div ref={rowRef} className="min-w-0 flex-1">
          <div className="md:flex md:flex-wrap md:items-baseline md:gap-x-3">
            {linked ? (
              // A name opens what it names and a phone number calls it; the words around them open the task.
              <div
                id={words}
                onMouseDown={keepsStill}
                onClick={open}
                className={clsx('under-links', WORDS, ticked && 'text-faint line-through')}
              >
                <button {...row(byKey, task.id)} aria-label={task.text} className="absolute inset-x-0 -inset-y-0.5" />
                <TaskLinks task={task} />
              </div>
            ) : (
              <button
                id={words}
                {...row(byKey, task.id)}
                onMouseDown={keepsStill}
                onClick={open}
                className={clsx(WORDS, ticked && 'text-faint line-through')}
              >
                {task.text}
              </button>
            )}
            <div className="mt-0.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-faint">
              {/* What isn't set yet (Add date, Repeat, Priority, Subtask) shows on hover, or on a phone once
                the row has focus, so a list reads as tasks rather than rows of controls. So does what already shows: a date the
                heading says, and the priority in the ring. The wrapper hides too: an empty one would still take a gap
                and push the rest of the line in. On desktop all of it sits beside the task, or under a long one. */}
              {(!toBuy || task.due) && <DueDate task={task} onChange={change} quiet={dated} />}
              {(!toBuy || task.time) && <TimeChoice task={task} onChange={change} />}
              {!task.done && (
                <>
                  {(!toBuy || task.repeat) && <RepeatChoice task={task} onChange={change} />}
                  {(!toBuy || !!task.priority) && <PriorityChoice task={task} onChange={change} />}
                </>
              )}
              {!toBuy && !task.done && !isSubtask && !task.shared_by && <WaitChoice task={task} onChange={change} />}
              {!toBuy && !task.done && !isSubtask && (
                <button
                  onClick={() => setAddingSub(true)}
                  title="Add a subtask"
                  className={clsx('items-center gap-1 hover:text-ink', WAITS)}
                >
                  <Plus className={WAITS_ICON} /> <Waits>Subtask</Waits>
                </button>
              )}
              {showList && task.list && !isSubtask && <span>#{task.list}</span>}
              {task.item_id && task.item_title !== null && (
                <button
                  onMouseDown={keepsStill}
                  onClick={() => openInside(`/?item=${task.item_id}`, true)}
                  className="flex items-center gap-1 hover:text-ink"
                >
                  <TaskItemIcon source={task.item_source} /> {task.item_title || 'Untitled'}
                </button>
              )}
              {task.link && (
                <button
                  onMouseDown={keepsStill}
                  onClick={() => openLink(task.link!)}
                  className="flex min-w-0 items-center gap-1 text-left hover:text-ink"
                >
                  <Mail size={11} className="shrink-0" /> <span className="line-clamp-1">{task.link_title || 'Email'}</span>
                </button>
              )}
            </div>
          </div>
          {!ticked && <TaskAsks task={task} onChange={change} onTick={toggle} />}
          {old && !ticked && !task.asks && !task.waiting ? (
            <TaskQuestion
              choices={[
                { label: 'Keep it', onClick: () => update.mutate({ kept: true }) },
                { label: thinking ? 'Thinking…' : 'Break it down', onClick: breakDown },
                { label: 'Let it go', onClick: () => drop('Let go') },
              ]}
            >
              On your list since {sinceLabel(old)}. Still want to do it?
            </TaskQuestion>
          ) : (
            stale && (
              <TaskQuestion
                choices={[
                  { label: 'Today', onClick: () => update.mutate({ due: format(new Date(), 'yyyy-MM-dd') }) },
                  { label: 'Next week', onClick: () => update.mutate({ due: snoozeDates().nextWeek }) },
                  { label: 'Drop', onClick: () => drop('Dropped') },
                ]}
              >
                Still want this?
              </TaskQuestion>
            )
          )}
        </div>
        <button
          onClick={() => drop('Task deleted')}
          aria-label="Delete task"
          aria-describedby={words}
          className="reveals tap relative rounded-lg p-1 text-faint invisible opacity-0 transition group-focus-within:visible group-focus-within:opacity-100 group-hover:visible group-hover:opacity-100 hover:text-ink"
        >
          <Trash2 size={14} />
        </button>
      </Swipe>
      {sheet}
      {subtasks?.map((s) => (
        <TaskRow key={s.id} task={s} isSubtask />
      ))}
      {addingSub && (
        <li className="ml-7 flex items-center gap-3 px-2 py-1.5">
          <CornerDownRight size={14} className="shrink-0 text-faint" />
          <input
            autoFocus
            enterKeyHint="done"
            placeholder="Subtask"
            aria-label="Subtask"
            onKeyDown={(e) => {
              const text = e.currentTarget.value.trim()
              if (e.key === 'Enter' && text) {
                addSub.mutate(text)
                e.currentTarget.value = ''
              }
              if (e.key === 'Escape') (e.preventDefault(), setAddingSub(false))
            }}
            onBlur={(e) => !e.target.value.trim() && setAddingSub(false)}
            className="min-w-0 flex-1 bg-transparent text-[0.9375rem] outline-none md:text-sm"
          />
        </li>
      )}
    </>
  )
}

function TaskItemIcon({ source }: { source?: string | null }) {
  const Icon = itemIcon({ kind: 'note', source })
  return <Icon size={11} />
}
