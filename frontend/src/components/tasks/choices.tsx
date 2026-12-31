import clsx from 'clsx'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Clock, Flag, List, Repeat, X } from 'lucide-react'
import { useRef, useState } from 'react'
import Choose from '../Choose'
import { api, type Task } from '../../api'
import DatePicker from '../DatePicker'
import { moveTask } from './moveTask'
import { openPicker } from '../../lib/ios'
import { daysUntil, dueLabel, REPEAT_CHOICES, repeatLabel } from '../../lib/tasks'

export type Changes = Parameters<typeof api.updateTask>[1]
export type Change = (changes: Changes) => void

interface Props {
  task: Task
  onChange: Change
  /** Show it whether or not it's set, where the task is open. */
  shown?: boolean
}

/**
 * Something that waits for the row: shown on hover, or on a phone once the task is tapped. On desktop it keeps its
 * place at the end of the line while it waits, so hovering moves nothing.
 */
export const WAITS =
  'reveals hidden group-focus-within:flex group-hover:flex md:invisible md:order-last md:flex md:group-focus-within:visible md:group-hover:visible'

/** Its icon: beside its words on a phone, and big enough to stand alone on desktop. */
export const WAITS_ICON = 'size-[11px] md:size-[13px]'

const PRIORITY_LABEL = ['No priority', 'Priority 1', 'Priority 2', 'Priority 3']

/** The words of something that waits: beside its icon on a phone. In a row on desktop the icon says it, with the words on hover,
 * so that all of them fit beside a task of ordinary length rather than leaving an empty line under it. */
export const Waits = ({ children }: { children: string }) => <span className="md:sr-only">{children}</span>

/** When a task is due, opening the date picker. `quiet` when something else on the page says it. */
export function DueDate({ task, onChange, quiet, shown }: Props & { quiet?: boolean }) {
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const overdue = !task.done && !!task.due && daysUntil(task.due) < 0
  return (
    <span className={clsx('relative', !shown && (!task.due || quiet) && !open && WAITS)}>
      <button ref={button} onClick={() => setOpen(!open)} className={clsx('tap hover:text-ink', overdue && 'text-muted')}>
        {task.due ? dueLabel(task.due) : 'Add date'}
      </button>
      {open && (
        <DatePicker
          anchor={button.current}
          value={task.due ?? ''}
          clearLabel="No date"
          onPick={(due) => onChange({ due: due || null })}
          onClose={() => setOpen(false)}
        />
      )}
    </span>
  )
}

/** The time of day a task is for, when the phone alerts. Tapping it opens the time picker. */
export function TimeChoice({ task, onChange, shown }: Props) {
  const input = useRef<HTMLInputElement>(null)
  const settle = useRef<ReturnType<typeof setTimeout>>(undefined)
  const open = () => {
    const el = input.current!
    el.value = task.time ?? ''
    openPicker(el)
  }
  // A computer's picker changes it with every hour and minute turned to, so it's saved once that stops.
  const picked = (time: string | null) => {
    clearTimeout(settle.current)
    settle.current = setTimeout(() => time !== task.time && onChange({ time }), 600)
  }
  if (task.done && !task.time) return null
  return (
    <span className={clsx('relative items-center gap-1', task.time || shown ? 'flex' : WAITS)}>
      <button onClick={open} title={task.time || shown ? undefined : 'Time'} className="tap flex items-center gap-1 hover:text-ink">
        {!task.time && <Clock className={shown ? 'size-[11px]' : WAITS_ICON} />} {task.time ?? (shown ? 'Time' : <Waits>Time</Waits>)}
      </button>
      {task.time && !task.done && (
        <button
          onClick={() => onChange({ time: null })}
          aria-label="Remove time"
          className={clsx('tap relative hover:text-ink', !shown && WAITS, !shown && 'md:absolute md:left-full')}
        >
          <X size={11} />
        </button>
      )}
      <input
        ref={input}
        type="time"
        tabIndex={-1}
        aria-label="Time"
        onChange={(e) => picked(e.target.value || null)}
        className="pointer-events-none absolute inset-0 opacity-0"
      />
    </span>
  )
}

/** How often a task comes round again. */
export function RepeatChoice({ task, onChange, shown }: Props) {
  const choices = [...new Set([...REPEAT_CHOICES, ...(task.repeat ? [task.repeat] : [])])]
  return (
    <Choose
      label="Repeat"
      value={task.repeat ?? ''}
      options={[{ value: '', label: 'Doesn’t repeat' }, ...choices.map((r) => ({ value: r, label: repeatLabel(r) }))]}
      onChange={(repeat) => onChange({ repeat: repeat || null })}
      title={task.repeat || shown ? undefined : 'Repeat'}
      className={clsx('tap items-center gap-1 hover:text-ink', task.repeat || shown ? 'flex' : WAITS)}
    >
      <Repeat className={task.repeat || shown ? 'size-[11px]' : WAITS_ICON} />{' '}
      {task.repeat ? repeatLabel(task.repeat) : shown ? 'Repeat' : <Waits>Repeat</Waits>}
    </Choose>
  )
}

/** How much a task matters. Its ring shows it all the time, so the words wait for the row. */
export function PriorityChoice({ task, onChange, shown }: Props) {
  return (
    <Choose
      label="Priority"
      value={task.priority}
      options={PRIORITY_LABEL.map((label, p) => ({ value: p, label }))}
      onChange={(priority) => onChange({ priority })}
      title={shown ? undefined : PRIORITY_LABEL[task.priority]}
      className={clsx('tap items-center gap-1 hover:text-ink', shown ? 'flex' : WAITS)}
    >
      <Flag className={shown ? 'size-[11px]' : WAITS_ICON} />{' '}
      {shown ? (task.priority ? PRIORITY_LABEL[task.priority] : 'Priority') : <Waits>{task.priority ? PRIORITY_LABEL[task.priority] : 'Priority'}</Waits>}
    </Choose>
  )
}

/** Which list a task is on: the way to move it without dragging. Someone else's list is in their library, so it isn't offered. */
export function ListChoice({ task }: Pick<Props, 'task'>) {
  const qc = useQueryClient()
  const lists = useQuery({ queryKey: ['tasks', 'lists'], queryFn: api.taskLists }).data?.filter((l) => !l.shared_by) ?? []
  const now = task.list ?? ''
  const same = (name: string) => name.toLowerCase() === now.toLowerCase()
  if (!lists.some((l) => !same(l.name))) return null
  return (
    <Choose
      label="List"
      value={now}
      options={[
        ...(lists.some((l) => same(l.name)) ? [] : [{ value: now, label: now || 'No list' }]),
        ...lists.map((l) => ({ value: same(l.name) ? now : l.name, label: l.name })),
      ]}
      onChange={(to) => void moveTask(qc, task, to)}
      className="tap flex items-center gap-1 hover:text-ink"
    >
      <List size={11} /> {now || 'List'}
    </Choose>
  )
}
