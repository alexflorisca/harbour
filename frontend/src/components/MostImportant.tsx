import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { format, parseISO } from 'date-fns'
import { ChevronRight, GripVertical } from 'lucide-react'
import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { api, type Reminder, type Task } from '../api'
import { TaskLinks } from './TaskText'
import { useDriveNames } from '../lib/driveLinks'
import { itemIcon } from '../lib/format'
import { daysUntil } from '../lib/tasks'
import { useToday } from '../lib/today'
import { leaveRow, row } from '../lib/rows'

export type TodayEntry = { kind: 'task'; task: Task } | { kind: 'reminder'; reminder: Reminder }

export const entryKey = (e: TodayEntry) => (e.kind === 'task' ? `t:${e.task.id}` : `r:${e.reminder.id}`)
const textOf = (e: TodayEntry) => (e.kind === 'task' ? e.task.text : e.reminder.text)
export const dueOf = (e: TodayEntry) => (e.kind === 'task' ? e.task.due : e.reminder.due)

/** 1 is the most important; anything without a priority comes after 3. */
export const priorityOf = (e: TodayEntry) => (e.kind === 'task' && e.task.priority) || 4

/**
 * Keys in the order the user chose. What has come in since goes above anything less important,
 * so a new priority 1 task isn't folded away, and otherwise at the end.
 */
export function inChosenOrder(entries: TodayEntry[], chosen: string[]): string[] {
  const place = (e: TodayEntry) => chosen.indexOf(entryKey(e))
  const order = entries.filter((e) => place(e) >= 0).sort((a, b) => place(a) - place(b))
  for (const e of entries.filter((e) => place(e) < 0)) {
    const at = order.findIndex((other) => priorityOf(other) > priorityOf(e))
    order.splice(at < 0 ? order.length : at, 0, e)
  }
  return order.map(entryKey)
}

/** The order the user dragged today's things into, if they have. One saved on an earlier day is yesterday's choice. */
export function useChosenOrder() {
  const day = useToday()
  const saved = useQuery({ queryKey: ['today-order'], queryFn: api.todayOrder })
  return { day, chosen: saved.data?.day === day ? saved.data.keys : [] }
}

/** How many are shown large, and before the rest unless told otherwise. */
const TOP = 3

/**
 * Today's tasks and reminders as the three that matter most, shown large, then the rest folded away. Rows are
 * dragged by their handle (or moved with the arrow keys on it) to choose the three; the order is saved for the day.
 * `entries` come in the suggested order, used until the user picks their own, and `shown` is how many come before the fold.
 * `action` is something to do with what's left, beside the fold or else below the list.
 */
export default function MostImportant({
  entries,
  shown = TOP,
  action,
  onTick,
  onOpen,
}: {
  entries: TodayEntry[]
  shown?: number
  action?: ReactNode
  onTick: (e: TodayEntry) => void
  onOpen: (e: TodayEntry) => void
}) {
  const qc = useQueryClient()
  const { day, chosen } = useChosenOrder()
  const save = useMutation({
    mutationFn: (keys: string[]) => api.setTodayOrder({ day, keys }),
    onSuccess: (o) => qc.setQueryData(['today-order'], o),
  })
  const [moving, setMoving] = useState<string[] | null>(null)
  const order = inChosenOrder(entries, moving ?? chosen)
  const byKey = new Map(entries.map((e) => [entryKey(e), e]))
  const rest = order.slice(shown)
  const [restOpen, setRestOpen] = useState(false)

  const list = useRef<HTMLUListElement>(null)
  const [drag, setDrag] = useState<{ key: string; grab: number; y: number } | null>(null)
  const rowOf = (k: string) => list.current?.querySelector<HTMLElement>(`[data-key="${CSS.escape(k)}"]`)

  // The dragged row follows the finger from wherever the reordering has put it in the list.
  useLayoutEffect(() => {
    if (!drag) return
    const el = rowOf(drag.key)
    if (!el) return
    el.style.transform = ''
    el.style.transform = `translateY(${drag.y - drag.grab - el.getBoundingClientRect().top}px)`
  })

  const commit = (keys: string[]) => {
    setMoving(keys)
    // Others for today may be in a list of their own, and keep their order.
    save.mutate([...keys, ...chosen.filter((k) => !byKey.has(k))])
  }
  const moveBy = (key: string, step: number) => {
    const i = order.indexOf(key)
    const to = i + step
    // With the rest folded away, a row can't be moved somewhere it would vanish.
    if (to < 0 || to >= (restOpen ? order.length : Math.min(shown, order.length))) return
    const next = order.filter((k) => k !== key)
    next.splice(to, 0, key)
    commit(next)
  }

  // The drag is followed on the window, not the handle: the handle's row moves in the list as it is dragged, and
  // a pointer captured by one element would be lost if that element were ever replaced.
  const start = (e: React.PointerEvent, key: string) => {
    const el = rowOf(key)
    if (!el || e.button !== 0) return
    e.preventDefault()
    const grab = e.clientY - el.getBoundingClientRect().top
    let current = order
    let dragged = false
    setMoving(current)
    setDrag({ key, grab, y: e.clientY })

    const onMove = (ev: PointerEvent) => {
      const y = ev.clientY
      dragged ||= Math.abs(y - e.clientY) > 4
      const others = current.filter((k) => k !== key && (rowOf(k)?.offsetHeight ?? 0) > 0)
      const before = others.find((k) => {
        const r = rowOf(k)!.getBoundingClientRect()
        return r.top + r.height / 2 > y
      })
      const next = current.filter((k) => k !== key)
      let at = before ? next.indexOf(before) : others.length ? next.indexOf(others[others.length - 1]) + 1 : 0
      if (!restOpen) at = Math.min(at, shown - 1)
      next.splice(at, 0, key)
      if (next.join() !== current.join()) {
        current = next
        setMoving(next)
      }
      setDrag({ key, grab, y })
    }
    const onEnd = (ev: PointerEvent) => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onEnd)
      window.removeEventListener('pointercancel', onEnd)
      const row = rowOf(key)
      if (row) {
        const from = row.style.transform
        row.style.transform = ''
        row.animate([{ transform: from || 'none' }, { transform: 'none' }], { duration: 300, easing: 'cubic-bezier(.32,.72,0,1)' })
      }
      setDrag(null)
      // A press moves it up one, for anyone who can't drag.
      if (!dragged && ev.type === 'pointerup' && order.indexOf(key) > 0) moveBy(key, -1)
      else commit(current)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onEnd)
    window.addEventListener('pointercancel', onEnd)
  }

  // One list for the three and the rest, so a row being dragged across the fold stays the same element.
  return (
    <>
      <ul ref={list} className={clsx(drag && 'select-none')}>
        {order.map((k, i) => {
          const e = byKey.get(k)
          if (!e) return null
          const folded = i >= shown && !restOpen
          return [
            i === shown && (
              <li key="fold" className="flex flex-wrap items-center gap-x-5">
                <button
                  {...row()}
                  onClick={() => setRestOpen(!restOpen)}
                  aria-expanded={restOpen}
                  className="flex items-center gap-1.5 py-2.5 text-left text-sm text-muted hover:text-ink"
                >
                  {restOpen ? 'Show fewer' : `Show ${rest.length} more`}
                  <ChevronRight size={14} className={clsx('transition-transform duration-300 ease-spring', restOpen && 'rotate-90')} />
                </button>
                {!restOpen && action}
              </li>
            ),
            <Row
              key={k}
              id={k}
              entry={e}
              big={i < Math.min(TOP, shown)}
              folded={folded}
              dragging={drag?.key === k}
              onTick={() => onTick(e)}
              onOpen={() => onOpen(e)}
              handle={{
                onPointerDown: (ev) => start(ev, k),
                onKeyDown: (ev) => {
                  if (ev.key === 'ArrowUp' || ev.key === 'ArrowDown') {
                    ev.preventDefault()
                    moveBy(k, ev.key === 'ArrowUp' ? -1 : 1)
                  }
                },
              }}
            />,
          ]
        })}
      </ul>
      {(restOpen || order.length <= shown) && action}
    </>
  )
}

function Row({
  id,
  entry,
  big,
  folded,
  dragging,
  onTick,
  onOpen,
  handle,
}: {
  id: string
  entry: TodayEntry
  big: boolean
  folded: boolean
  dragging: boolean
  onTick: () => void
  onOpen: () => void
  handle: React.HTMLAttributes<HTMLButtonElement>
}) {
  const { named } = useDriveNames([textOf(entry)])
  const text = named(textOf(entry))
  const due = dueOf(entry)
  const late = !!due && daysUntil(due) < 0
  const Icon = entry.kind === 'reminder' ? itemIcon({ kind: entry.reminder.item_kind, source: entry.reminder.item_source }) : null
  return (
    <li
      data-key={id}
      inert={folded}
      className={clsx(
        '-mx-2 grid transition-[grid-template-rows,opacity] duration-500 ease-sheet',
        folded ? 'grid-rows-[0fr] opacity-0' : 'grid-rows-[1fr]',
        dragging && 'relative z-10',
      )}
    >
      {/* Padding lives inside the clipped box, so a folded row closes to nothing. */}
      <div className={clsx('min-h-0', !dragging && 'overflow-hidden')}>
        <div
          className={clsx(
            'group flex items-center gap-3 rounded-xl px-2 transition-[box-shadow,background-color]',
            big ? 'py-2.5' : 'py-1.5',
            dragging && 'bg-panel shadow-lift',
          )}
        >
          <button
            aria-label={`Mark “${text}” done`}
            onClick={() => {
              onTick()
            }}
            className={clsx(
              'press tap relative grid shrink-0 place-items-center rounded-full border-2 transition',
              big ? 'size-6' : 'size-5',
              big ? 'border-accent/80 hover:border-accent' : 'border-faint hover:border-accent',
            )}
          />
          <div className="under-links flex min-w-0 flex-1 items-center gap-2 hover:text-accent">
            <button
              {...row({ x: () => (leaveRow(), onTick()) })}
              onClick={onOpen}
              aria-label={[text, entry.kind === 'task' && entry.task.time].filter(Boolean).join(', ')}
              className="absolute inset-0 rounded-lg"
            />
            {Icon && <Icon size={14} className="shrink-0 text-faint" />}
            <span
              className={clsx(
                'min-w-0 flex-1 transition-colors',
                big ? 'line-clamp-2 text-[1.0625rem] leading-snug font-semibold tracking-tight' : 'truncate',
              )}
            >
              {entry.kind === 'task' ? <TaskLinks task={entry.task} /> : text}
            </span>
            {entry.kind === 'task' && entry.task.time && !late && (
              <span className="shrink-0 text-sm text-muted tabular-nums">{entry.task.time}</span>
            )}
            {late && <span className="shrink-0 text-xs text-muted">from {format(parseISO(due!), 'EEE')}</span>}
          </div>
          <button
            {...handle}
            aria-label={`Move “${text}”. Use the arrow keys to move it up or down.`}
            title="Drag to reorder, or press to move up"
            className="tap shrink-0 cursor-grab touch-none rounded-lg p-1.5 text-faint transition hover:bg-raised hover:text-ink active:cursor-grabbing on-hover"
          >
            <GripVertical size={16} />
          </button>
        </div>
      </div>
    </li>
  )
}
