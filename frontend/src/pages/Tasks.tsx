import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { Camera, ChevronRight, ListChecks, ShoppingCart, UserPlus, Users } from 'lucide-react'
import { startTransition, useEffect, useRef, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { ask } from '../lib/ask'
import { api, type Task, type TaskList } from '../api'
import QuickAdd from '../components/QuickAdd'
import { useAddHere } from '../lib/addHere'
import { daysUntil, subtasksOf } from '../lib/tasks'
import Loading from '../components/Loading'
import { PlaceholderRows } from '../components/Placeholder'
import { useScrolledHairline } from '../lib/scrolled'
import { EmptyState } from '../components/EmptyState'
import PageHeader, { HeaderButton } from '../components/PageHeader'
import { settle, useGone } from '../components/tasks/gone'
import { ShareList } from '../components/tasks/ShareList'
import { Gulls } from '../components/tasks/Gulls'
import { TaskRow } from '../components/tasks/TaskRow'
import { useOpenTask } from '../components/tasks/useOpenTask'
import { useTasks } from '../components/tasks/useTasks'
import { useModules } from '../modules'

/** `dated` groups say in their heading when every task in them is due. */
const GROUPS: { label: string; dated?: boolean; test: (t: Task) => boolean }[] = [
  // Those with a question come first, or one with no date would ask it at the bottom of a long list.
  { label: 'Worth a look', test: (t) => !!t.asks },
  { label: 'Carried over', test: (t) => !!t.due && daysUntil(t.due) < 0 },
  { label: 'Today', dated: true, test: (t) => !!t.due && daysUntil(t.due) === 0 },
  { label: 'Tomorrow', dated: true, test: (t) => !!t.due && daysUntil(t.due) === 1 },
  { label: 'Next 7 days', test: (t) => !!t.due && daysUntil(t.due) > 1 && daysUntil(t.due) <= 7 },
  { label: 'Later', test: (t) => !!t.due && daysUntil(t.due) > 7 },
  { label: 'No date', test: (t) => !t.due },
]

/** Each task in the first group that takes it. The day's old task, when it has no date, has a place of its own after
 * today's, or nobody would see it being asked about. */
function groupsOf(tasks: Task[], old?: string) {
  const isOld = (t: Task) => t.id === old && !t.due && !t.asks
  const after = GROUPS.findIndex((g) => g.label === 'Today') + 1
  const groups = [...GROUPS.slice(0, after), { label: 'From a while ago', test: isOld }, ...GROUPS.slice(after)]
  const groupOf = (t: Task) => groups.find((g) => g.test(t))
  return groups.map((g) => ({ ...g, tasks: tasks.filter((t) => groupOf(t) === g) })).filter((g) => g.tasks.length)
}

/** What to buy, in the order of a shop: each aisle's things together, the same ones beside each other. What has more under
 * it, such as what to look for in the cupboard, comes last, and those are in the same order. */
function aislesOf(tasks: Task[], childrenOf: (id: string) => Task[]) {
  const groups = new Map<string, Task[]>()
  for (const t of inAisles(tasks)) {
    const name = childrenOf(t.id).length ? '' : (t.aisle?.name ?? 'Just added')
    groups.set(name, [...(groups.get(name) ?? []), t])
  }
  return [...groups]
    .sort(([a], [b]) => Number(!a) - Number(!b))
    .map(([label, tasks]) => ({ label, dated: false, tasks }))
}

const inAisles = (tasks: Task[]) =>
  // One the server hasn't placed yet is at the top.
  [...tasks].sort((a, b) => (a.aisle?.at ?? -1) - (b.aisle?.at ?? -1) || (a.aisle?.thing ?? '').localeCompare(b.aisle?.thing ?? ''))

/** The least height of a task's row, in pixels. */
const ROW = 36

/** The groups to draw. A long list starts with what fits on the screen, and the rest follows a moment later, so that the
 * page answers a tap on it at once. */
function useFirstRows<G extends { tasks: Task[] }>(groups: G[], list: string | null): G[] {
  const [whole, setWhole] = useState<{ list: string | null }>()
  const isWhole = !!whole && whole.list === list
  useEffect(() => {
    if (!isWhole) startTransition(() => setWhole({ list }))
  }, [isWhole, list])
  return isWhole ? groups : firstRows(groups, Math.ceil(window.innerHeight / ROW))
}

function firstRows<G extends { tasks: Task[] }>(groups: G[], most: number): G[] {
  const first: G[] = []
  for (const g of groups) {
    const tasks = g.tasks.slice(0, most)
    if (!tasks.length) break
    first.push({ ...g, tasks })
    most -= tasks.length
  }
  return first
}

/** How often a shared list is looked at again, as someone else may be ticking things off in the same shop. */
const SHARED_EVERY_MS = 5_000

/** `onScanList` is absent when nothing on the server can read handwriting. `shopping` is the shopping list as a page of
 * its own, with nothing about the other lists, or as a tab of the module's page that takes it in. */
export default function TasksPage({ onScanList, shopping }: { onScanList?: () => void; shopping?: boolean }) {
  const { hairline, onScroll } = useScrolledHairline()
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const { id: focus } = useOpenTask()
  const [showDone, setShowDone] = useState(false)
  const [showWaiting, setShowWaiting] = useState(false)
  // Text for the add box, from a search that found nothing. `at` starts the box over for each one, and it leaves the
  // page's history so that coming back doesn't offer it again.
  const [adding, setAdding] = useState({ text: '', at: '' })
  const { state, key } = useLocation()
  const asked = (state as { add?: string } | null)?.add
  useEffect(() => {
    if (!asked) return
    setAdding({ text: asked, at: key })
    setParams((p) => p, { replace: true, state: null })
  }, [asked, key, setParams])
  const { shoppingIn } = useModules()
  const within = shopping ? shoppingIn : undefined
  const scroller = useRef<HTMLDivElement>(null)
  const addBox = useRef<HTMLDivElement>(null)
  const [sharing, setSharing] = useState(false)
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const lists = useQuery({
    queryKey: ['tasks', 'lists'],
    queryFn: api.taskLists,
    refetchInterval: (q) => q.state.data?.some(isShared) && SHARED_EVERY_MS,
  })
  const toBuy = lists.data?.find((l) => l.shopping)?.name ?? 'Shopping'
  const list = shopping ? toBuy : params.get('list')
  const refetchInterval = lists.data?.some((l) => isShared(l) && (!list || sameName(l.name, list))) && SHARED_EVERY_MS
  const { query: open, data: openData, loaded: openLoaded } = useTasks('open', list, refetchInterval)
  const { query: done, data: doneData, loaded: doneLoaded } = useTasks('done', list, refetchInterval)
  // What is ticked goes at once, and so does a heading with nothing left under it.
  const { without } = useGone()
  const openTasks = openData && without(openData)
  const doneTasks = doneData && without(doneData)
  useEffect(() => {
    if (openLoaded && doneLoaded) settle([...openLoaded, ...doneLoaded])
  }, [openLoaded, doneLoaded])
  // The list being looked at. One with nothing on it yet isn't known to the server, and can be shared all the same.
  const current = list ? (lists.data?.find((l) => sameName(l.name, list)) ?? { name: list, open: 0 }) : null
  // Without accounts there's nobody to share with.
  const canShare = !!current && !!caps.data?.account
  // The first time, everything above the tasks arrives at once, so the add box isn't pushed down as it's reached for.
  const [ready, setReady] = useState(false)
  if (!ready && !open.isLoading && !done.isLoading && !lists.isLoading) setReady(true)
  const old = useQuery({ queryKey: ['tasks', 'old'], queryFn: api.oldTask })
  const clear = useMutation({
    mutationFn: api.clearDoneTasks,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['tasks'] }),
  })

  // Subtasks sit under their parent; one whose parent isn't in this list shows on its own.
  const openIds = new Set((openTasks ?? []).map((t) => t.id))
  const childrenOf = (id: string) => inAisles(subtasksOf(id, openTasks))
  const top = (openTasks ?? []).filter((t) => !t.parent_id || !openIds.has(t.parent_id))
  const waiting = top.filter((t) => t.waiting)
  // Among all the tasks, what's to buy is a line that leads to it: it isn't for any day, and there's a lot of it.
  const shoppingLeft = list ? [] : top.filter((t) => !t.waiting && !t.due && !t.asks && sameName(t.list ?? '', toBuy))
  const here = top.filter((t) => !t.waiting && !shoppingLeft.includes(t))
  const onShopping = !!list && sameName(list, toBuy)
  const undated = (t: Task) => onShopping && !t.due && !t.asks
  const grouped = [...groupsOf(here.filter((t) => !undated(t)), old.data?.id), ...aislesOf(here.filter(undated), childrenOf)]
  const drawn = useFirstRows(grouped, list)
  // A list with nothing left on it drops out, unless it's shared or the one being looked at.
  const shownLists = (lists.data ?? []).filter((l) => l.open > 0 || l.shopping || isShared(l) || sameName(l.name, list ?? ''))
  const pick = (name: string | null) => setParams(name ? { list: name } : {})
  // A linked task that isn't open is a completed one, so the completed list opens to show it. So does the waiting one.
  useEffect(() => {
    if (focus && openData && !openData.some((t) => t.id === focus)) setShowDone(true)
    if (focus && waiting.some((t) => t.id === focus)) setShowWaiting(true)
  }, [focus, openData]) // eslint-disable-line react-hooks/exhaustive-deps

  useAddHere(onShopping ? 'Item' : 'Task', () => {
    scroller.current?.scrollTo({ top: 0 })
    requestAnimationFrame(() => addBox.current?.querySelector('input')?.focus())
  })

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-panel">
      <PageHeader
        title={within?.title ?? list ?? 'Tasks'}
        icon={within ? within.icon : shopping ? ShoppingCart : ListChecks}
        hairline={hairline}
        actions={
          canShare && (
            <HeaderButton
              icon={isShared(current) ? Users : UserPlus}
              title={isShared(current) ? sharedWords(current) : 'Share this list'}
              active={isShared(current)}
              onClick={() => setSharing(true)}
            />
          )
        }
      >
        {within && <within.Header />}
      </PageHeader>
      {sharing && canShare && (
        <ShareList
          list={current}
          onClose={() => setSharing(false)}
          onLeft={() => {
            setSharing(false)
            if (!shopping) pick(null)
          }}
        />
      )}
      <div ref={scroller} className="flex-1 animate-fade overflow-y-auto" onScroll={onScroll}>
        <div className="mx-auto max-w-2xl px-4 pt-2 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pt-5 md:pb-8">
          {!ready ? (
            <PlaceholderRows />
          ) : (
            <>
              {!shopping && !!shownLists.length && <Pills lists={shownLists} list={list} onPick={pick} />}
              {!shopping && openData && (
                <Gulls of={list} open={openData} done={doneData ?? []} settled={!open.isFetching && !done.isFetching} />
              )}
              <div ref={addBox} className="mb-6 flex items-start gap-2">
                <QuickAdd
                  key={adding.at}
                  list={list}
                  initial={adding.text}
                  autoFocus={!!adding.text}
                  placeholder={onShopping ? 'Add things to buy, like “milk, eggs”' : list ? `New task for ${list}` : 'New task, like “post parcel fri”'}
                  className="min-w-0 flex-1"
                />
                {onScanList && (
                  <button
                    onClick={onScanList}
                    aria-label="Scan a to-do list"
                    title="Turn a photo of a handwritten list into tasks"
                    className="press grid size-11 shrink-0 place-items-center rounded-xl bg-raised text-muted transition hover:text-ink"
                  >
                    <Camera size={18} />
                  </button>
                )}
              </div>
              <Loading query={open} what="your tasks" />
              {openData && !here.length && !shoppingLeft.length && (
                <EmptyState
                  // With the picture above, a second one would be too much.
                  scene={shopping ? 'list' : undefined}
                  icon={<ListChecks size={22} />}
                  title={onShopping ? 'Nothing to buy' : list ? `Nothing left on ${list}` : 'All clear'}
                >
                  {onShopping
                    ? 'Type above, or tell Speak “add onions to the shopping list”. In the box for any task, “shopping-onions” goes here too.'
                    : 'Type a task above. “tomorrow” gives it a date, “at 3pm” a time, “every monday” repeats it, “#home” puts it on a list.'}
                </EmptyState>
              )}
              {drawn.map((g) => (
                <section key={g.label} className="mb-5">
                  {g.label && !(onShopping && grouped.length === 1 && !g.tasks[0].due) && <h2 className="mb-1 px-2 group-label">{g.label}</h2>}
                  <ul>
                    {g.tasks.map((t) => (
                      <TaskRow
                        key={t.id}
                        task={t}
                        showList={!list}
                        dated={g.dated}
                        subtasks={childrenOf(t.id)}
                        old={old.data?.id === t.id ? old.data.since : undefined}
                      />
                    ))}
                  </ul>
                </section>
              ))}
              {!!shoppingLeft.length && (
                <Link to="/shopping" className="press flex items-center gap-3 rounded-lg px-2 py-2 text-[0.9375rem] hover:bg-raised/60 md:text-sm">
                  <ShoppingCart size={18} className="shrink-0 text-muted" />
                  <span>Shopping</span>
                  <ChevronRight size={14} className="ml-auto shrink-0 text-faint" />
                </Link>
              )}
              {!!waiting.length && (
                <div className="mt-6 text-xs text-muted">
                  <button
                    onClick={() => setShowWaiting((s) => !s)}
                    aria-expanded={showWaiting}
                    className="tap relative flex items-center gap-1 px-2 hover:text-ink"
                  >
                    <ChevronRight size={13} className={clsx('transition', showWaiting && 'rotate-90')} /> Waiting for someone
                    <span className="tabular-nums opacity-60">{waiting.length}</span>
                  </button>
                  {showWaiting && (
                    <ul className="mt-1">
                      {waiting.map((t) => (
                        <TaskRow key={t.id} task={t} showList={!list} subtasks={childrenOf(t.id)} />
                      ))}
                    </ul>
                  )}
                </div>
              )}
              <div className="mt-6 flex items-center gap-2 px-2 text-xs text-muted">
                <button onClick={() => setShowDone((s) => !s)} className="tap relative flex items-center gap-1 hover:text-ink">
                  <ChevronRight size={13} className={clsx('transition', showDone && 'rotate-90')} /> Completed
                </button>
                {showDone && doneTasks?.some((t) => !t.shared_by) && (
                  <button
                    onClick={async () => {
                      const sure = await ask({
                        title: 'Clear completed tasks?',
                        body: 'They’re deleted for good, on every list.',
                        action: 'Clear',
                        danger: true,
                      })
                      if (sure) clear.mutate()
                    }}
                    className="tap ml-auto hover:text-danger"
                  >
                    Clear completed
                  </button>
                )}
              </div>
              {showDone && (
                <ul className="mt-1">
                  {doneTasks?.map((t) => (
                    <TaskRow key={t.id} task={t} showList={!list} />
                  ))}
                  {doneTasks && !doneTasks.length && <li className="px-2 py-2 text-sm text-muted">Nothing completed yet</li>}
                </ul>
              )}
            </>
          )}
        </div>
      </div>
    </main>
  )
}

const sameName = (a: string, b: string) => a.toLowerCase() === b.toLowerCase()
const isShared = (l: TaskList) => !!l.shared_by || !!l.shared_with?.length
const sharedWords = (l: TaskList) =>
  l.shared_by ? `Shared by ${l.shared_by}` : `Shared with ${new Intl.ListFormat('en-GB').format(l.shared_with ?? [])}`

/** The lists to choose from. The one tapped is marked at once, before its tasks are drawn. */
function Pills({ lists, list, onPick }: { lists: TaskList[]; list: string | null; onPick: (name: string | null) => void }) {
  const [tapped, setTapped] = useState<{ name: string | null; from: string | null } | null>(null)
  // Once the page has moved, to that one or by going back, the page says which it is.
  if (tapped && tapped.from !== list) setTapped(null)
  const active = tapped ? tapped.name : list
  const pick = (name: string | null) => {
    setTapped({ name, from: list })
    onPick(name)
  }
  return (
    <div className="mb-4 flex flex-wrap gap-1.5">
      <Pill label="All" active={!active} onClick={() => pick(null)} />
      {lists.map((l) => (
        <Pill
          key={l.name}
          label={l.name}
          count={l.open}
          shopping={l.shopping}
          shared={isShared(l) ? sharedWords(l) : undefined}
          active={!!active && sameName(active, l.name)}
          onClick={() => pick(l.name)}
        />
      ))}
    </div>
  )
}

function Pill({
  label,
  count,
  shopping,
  shared,
  active,
  onClick,
}: {
  label: string
  count?: number
  shopping?: boolean
  /** Who it's shared with, for a shared list. */
  shared?: string
  active: boolean
  onClick: () => void
}) {
  return (
    <button onClick={onClick} title={shared} aria-pressed={active} className="pill-filter">
      {shared && <Users size={12} aria-label={shared} className="mr-1.5 inline-block align-[-0.1em]" />}
      {shopping && !shared && <ShoppingCart size={12} aria-hidden className="mr-1.5 inline-block align-[-0.1em]" />}
      {label}
      {!!count && <span className="ml-1.5 tabular-nums opacity-60">{count}</span>}
    </button>
  )
}
