import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { Check, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api, type Task } from '../../api'
import { mentionParts, rememberPicked } from '../../lib/mentions'
import { ToolButton } from '../item/parts'
import { Beside } from '../Beside'
import { RelatedEmails, RelatedFiles, RelatedPeople, sameEmail } from '../Related'
import SheetHeader from '../SheetHeader'
import Sheet from '../Sheet'
import { TaskLinks } from '../TaskText'
import { DueDate, ListChoice, PriorityChoice, RepeatChoice, TimeChoice } from './choices'
import { PRIORITY_RING, TaskRow } from './TaskRow'
import { useTask } from './useTask'
import { TaskAsks, WaitChoice } from './Waiting'

// The whole of a chip is the button, not just its words.
const CHIP =
  '[&>*]:rounded-full [&>*]:border [&>*]:border-line [&>button]:px-3 [&>button]:py-1.5 [&>span>button]:px-3 [&>span>button]:py-1.5 [&>span>button+button]:-ml-3'

/** An open task: change it, and see what helps get it done. */
export function TaskSheet({ task, subtasks, onClose }: { task: Task; subtasks: Task[]; onClose: () => void }) {
  const [editing, setEditing] = useState(false)
  const { update, change, ticked, toggle, drop, addSub } = useTask(task, subtasks)
  const needs = useQuery({
    queryKey: ['tasks', 'needs', task.id, task.text],
    queryFn: () => api.taskNeeds(task.id),
    staleTime: 60_000,
  }).data
  // While the words are being changed, a tap outside or Escape only ends that.
  const close = () => {
    if (!editing) onClose()
  }
  const tick = () => {
    toggle()
    // Back to the list, which says it's done and offers Undo.
    if (!ticked) onClose()
  }
  const trash = () => {
    drop('Task deleted')
    onClose()
  }
  const edit = () => {
    // So a name is deleted whole.
    for (const part of mentionParts(task.text, task.mentions)) if (typeof part !== 'string') rememberPicked(part.name)
    setEditing(true)
  }
  const emails = needs?.emails ?? []
  // The email it was made from is there whether or not Harbour has read it.
  const source = task.link && !emails.some((e) => sameEmail(e.link, task.link!))
  const from = source ? [{ title: task.link_title || 'Email', from: '', at: task.created_at, link: task.link! }] : []

  return (
    <Sheet label={task.text} onClose={close} size="lg" swipeToClose={!editing} onTrash={trash}>
      <SheetHeader
        before={
          <button
            onClick={tick}
            aria-label={ticked ? 'Mark not done' : 'Mark done'}
            className={clsx(
              'tap relative mt-1 grid size-[22px] shrink-0 place-items-center rounded-full border transition',
              ticked ? 'border-accent bg-accent text-white' : clsx(PRIORITY_RING[task.priority] ?? 'border-faint', 'hover:border-accent'),
            )}
          >
            {ticked && <Check size={14} strokeWidth={3} />}
          </button>
        }
        title={
          editing ? (
            <textarea
              autoFocus
              rows={1}
              enterKeyHint="done"
              aria-label="Task"
              defaultValue={task.text}
              onFocus={(e) => e.target.setSelectionRange(task.text.length, task.text.length)}
              onBlur={(e) => {
                setEditing(false)
                const text = e.target.value.replace(/\s*\n\s*/g, ' ').trim()
                if (text && text !== task.text) update.mutate({ text })
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  e.currentTarget.blur()
                }
                if (e.key === 'Escape') {
                  e.stopPropagation()
                  e.currentTarget.value = task.text
                  e.currentTarget.blur()
                }
              }}
              className="field-sizing-content block w-full resize-none bg-transparent text-lg leading-snug font-semibold outline-none"
            />
          ) : (
            // A name opens what it names and a number calls it; the words around them are changed with a tap.
            <h2
              title="Change the words"
              onClick={edit}
              className={clsx(
                'under-links cursor-text text-lg leading-snug font-semibold break-words',
                ticked && 'text-faint line-through',
              )}
            >
              <button
                type="button"
                aria-label="Change the words"
                onClick={(e) => (e.stopPropagation(), edit())}
                className="absolute inset-0 cursor-text"
              />
              <TaskLinks task={task} />
            </h2>
          )
        }
        actions={<ToolButton icon={<Trash2 size={15} />} label="Delete task" onClick={trash} />}
        onClose={onClose}
      />
      <div className="-mx-5 mt-3 min-h-0 flex-1 overflow-y-auto overscroll-contain px-5">
        <div className={clsx('flex flex-wrap items-center gap-2 text-sm text-muted', CHIP)}>
          <DueDate task={task} onChange={change} shown />
          <TimeChoice task={task} onChange={change} shown />
          {!task.done && (
            <>
              <RepeatChoice task={task} onChange={change} shown />
              <PriorityChoice task={task} onChange={change} shown />
              {!task.parent_id && !task.shared_by && <ListChoice task={task} />}
              {!task.parent_id && !task.shared_by && <WaitChoice task={task} onChange={change} shown />}
            </>
          )}
        </div>
        {!task.done && <TaskAsks task={task} onChange={change} onTick={tick} />}
        <Beside about={`task:${task.id}`}>
          {needs && <RelatedPeople people={needs.people} organisations={needs.organisations} />}
          <RelatedEmails emails={[...from, ...emails]} madeFrom={task.link} />
          {needs && <RelatedFiles files={needs.files} notes={needs.notes} />}
        </Beside>
        {!task.parent_id && (!task.done || subtasks.length > 0) && (
          <section className="mt-5">
            <h3 className="group-label">Subtasks</h3>
            <ul className="-mx-2 mt-1">
              {subtasks.map((s) => (
                <TaskRow key={s.id} task={s} />
              ))}
            </ul>
            {!task.done && (
              <input
                enterKeyHint="done"
                placeholder="Add a subtask"
                aria-label="Add a subtask"
                onKeyDown={(e) => {
                  const text = e.currentTarget.value.trim()
                  if (e.key !== 'Enter' || !text) return
                  addSub.mutate(text)
                  e.currentTarget.value = ''
                }}
                className="field mt-1"
              />
            )}
          </section>
        )}
      </div>
    </Sheet>
  )
}
