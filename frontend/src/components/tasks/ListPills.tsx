import { useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { ArrowRight, ShoppingCart, Users } from 'lucide-react'
import { useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import type { Task, TaskList } from '../../api'
import { sameName } from '../../lib/tasks'
import { DriveText } from '../DriveText'
import { PRIORITY_RING } from './TaskRow'
import { moveTask } from './moveTask'
import { placeGhost, useDragTask, type Held } from './useDragTask'

export const isShared = (l: TaskList) => !!l.shared_by || !!l.shared_with?.length
export const sharedWords = (l: TaskList) =>
  l.shared_by ? `Shared by ${l.shared_by}` : `Shared with ${new Intl.ListFormat('en-GB').format(l.shared_with ?? [])}`

/** How long the lists stay in sight after a drop, for the count to be seen going up. */
const LANDED_MS = 500

/** Held at the top of the page, with the rows fading out under them. */
const DOCKED =
  'sticky top-0 z-20 bg-panel after:pointer-events-none after:absolute after:inset-x-0 after:top-full after:h-3 after:bg-linear-to-b after:from-panel after:to-transparent'

/**
 * The lists to choose from. The one tapped is marked at once, before its tasks are drawn.
 *
 * One of `tasks` picked up in `area` can be dropped on a list to move it there. While it's held the lists stay at the
 * top of the page, however far down it was.
 */
export function ListPills({
  lists,
  list,
  onPick,
  area,
  tasks,
}: {
  lists: TaskList[]
  list: string | null
  onPick: (name: string | null) => void
  area: HTMLElement | null
  tasks: Task[]
}) {
  const qc = useQueryClient()
  const [tapped, setTapped] = useState<{ name: string | null; from: string | null } | null>(null)
  // Once the page has moved, to that one or by going back, the page says which it is.
  if (tapped && tapped.from !== list) setTapped(null)
  const active = tapped ? tapped.name : list
  const pick = (name: string | null) => {
    setTapped({ name, from: list })
    onPick(name)
  }

  // The lists there were when a task was picked up. They hold their places until it has landed, though one may be empty by then.
  const [kept, setKept] = useState<TaskList[] | null>(null)
  const [landed, setLanded] = useState<string | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const { held, ghost, pills } = useDragTask(area, tasks, {
    onLift: () => {
      clearTimeout(timer.current)
      setLanded(null)
      setKept(lists)
    },
    onDrop: (task, to) => {
      setLanded(to)
      void moveTask(qc, task, to)
    },
    onEnd: (dropped) => {
      const done = () => {
        setKept(null)
        setLanded(null)
      }
      if (dropped) timer.current = setTimeout(done, LANDED_MS)
      else done()
    },
  })
  useSlideIn(pills, !!kept)
  const shown = kept?.map((k) => lists.find((l) => sameName(l.name, k.name)) ?? { ...k, open: 0 }) ?? lists
  // Someone else's list is in their library, so nothing of one's own can go on it.
  const takes = (l: TaskList) => !!held && !l.shared_by && !sameName(l.name, held.task.list ?? '')

  return (
    <>
      <div ref={pills} className={clsx('-mx-4 -mt-2 mb-2 flex flex-wrap gap-1.5 px-4 py-2', kept && DOCKED)}>
        <Pill label="All" active={!active} dimmed={!!held} onClick={() => pick(null)} />
        {shown.map((l) => (
          <Pill
            key={l.name}
            label={l.name}
            count={l.open}
            shopping={l.shopping}
            shared={isShared(l) ? sharedWords(l) : undefined}
            active={!!active && sameName(active, l.name)}
            takes={takes(l)}
            dimmed={!!held && !takes(l) && landed !== l.name}
            over={held?.over === l.name}
            landed={landed === l.name}
            onClick={() => pick(l.name)}
          />
        ))}
      </div>
      {held && createPortal(<Ghost ref={ghost} held={held} />, document.body)}
    </>
  )
}

/** Brings the lists down from the top of the page when they are held there from further up. */
function useSlideIn(pills: RefObject<HTMLDivElement | null>, docked: boolean) {
  useLayoutEffect(() => {
    const el = pills.current
    if (!docked || !el || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    // Where they would be if they weren't held: out of sight, or already here.
    el.style.position = 'static'
    const away = el.getBoundingClientRect().top
    el.style.position = ''
    if (el.getBoundingClientRect().top - away > 1)
      el.animate([{ translate: '0 -100%' }, { translate: '0 0' }], { duration: 320, easing: 'cubic-bezier(0.32, 0.72, 0, 1)' })
  }, [docked, pills])
}

/** The task as it's carried: a small card at the pointer, which says where it would go. */
function Ghost({ ref, held }: { ref: RefObject<HTMLDivElement | null>; held: Held }) {
  const { task, under, touch, over } = held
  // Placed once; from then on it's moved directly.
  const [at] = useState(held)
  useLayoutEffect(() => placeGhost(ref.current, at.x, at.y, at.touch), [ref, at])
  return (
    <div ref={ref} aria-hidden className="pointer-events-none fixed top-0 left-0 z-50 size-0 will-change-transform">
      <div
        // Clear of the finger, or beside the mouse. On a list it moves down, so the list can be seen.
        className={clsx(
          'absolute w-max max-w-[min(17rem,70vw)] origin-top transition-transform',
          touch && '-translate-x-1/2',
          over ? 'top-7' : touch ? '-top-14' : 'top-2',
        )}
      >
        <div className="animate-pop rounded-xl border border-line bg-panel px-3 py-2 shadow-float">
          <div className="flex items-center gap-2.5 text-sm">
            <span className={clsx('size-4 shrink-0 rounded-full border', PRIORITY_RING[task.priority] ?? 'border-faint')} />
            <span className="truncate">
              <DriveText text={task.text} />
            </span>
            {under > 0 && <span className="shrink-0 rounded-full bg-raised px-1.5 text-xs text-muted tabular-nums">+{under}</span>}
          </div>
          {over && (
            <div className="mt-1 flex animate-fade items-center gap-1.5 text-xs font-medium text-accent">
              <ArrowRight size={12} className="mx-0.5 shrink-0" /> <span className="truncate">{over}</span>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function Pill({
  label,
  count,
  shopping,
  shared,
  active,
  takes,
  dimmed,
  over,
  landed,
  onClick,
}: {
  label: string
  count?: number
  shopping?: boolean
  /** Who it's shared with, for a shared list. */
  shared?: string
  active: boolean
  /** The task being held can be dropped here. */
  takes?: boolean
  /** It can't. */
  dimmed?: boolean
  /** Letting go now would put it here. */
  over?: boolean
  /** One was just dropped here. */
  landed?: boolean
  onClick: () => void
}) {
  return (
    <button
      onClick={onClick}
      title={shared}
      aria-pressed={active}
      data-list={takes ? label : undefined}
      className={clsx(
        'pill-filter',
        takes && !over && 'border-accent/50 text-ink',
        dimmed && 'opacity-40',
        over && 'z-10 scale-115 border-accent bg-accent text-white ease-spring hover:text-white',
        landed && !over && 'animate-landed border-accent bg-accent-soft text-accent',
      )}
    >
      {shared && <Users size={12} aria-label={shared} className="mr-1.5 inline-block align-[-0.1em]" />}
      {shopping && !shared && <ShoppingCart size={12} aria-hidden className="mr-1.5 inline-block align-[-0.1em]" />}
      {label}
      {!!count && <span className="ml-1.5 tabular-nums opacity-60">{count}</span>}
    </button>
  )
}
