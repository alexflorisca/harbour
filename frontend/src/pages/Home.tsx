import { useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { addDays, format } from 'date-fns'
import { Fragment, useEffect, useState } from 'react'
import { openInside } from '../lib/openLink'
import { toast } from 'sonner'
import { api } from '../api'
import BackupNotice from '../components/BackupNotice'
import ClaudeNotice from '../components/ClaudeNotice'
import { Middle, OVER_BACKDROP, useBackdrop } from '../components/Backdrop'
import MenuButton from '../components/MenuButton'
import SearchButton from '../components/SearchButton'
import MostImportant, { dueOf, entryKey, inChosenOrder, useChosenOrder, type TodayEntry } from '../components/MostImportant'
import PullIndicator from '../components/PullIndicator'
import SetupProgress from '../components/SetupProgress'
import { useScrolledHairline } from '../lib/scrolled'
import { showError } from '../lib/showError'
import { sayTicked } from '../lib/ticked'
import { plural } from '../lib/format'
import { doneToday, shoppingName } from '../lib/shop'
import { useDriveNames } from '../lib/driveLinks'
import { BIRTHDAYS } from '../lib/people'
import { row } from '../lib/rows'
import { daysUntil } from '../lib/tasks'
import { usePullToRefresh } from '../lib/usePullToRefresh'
import { useModules } from '../modules'
import { birthdays } from './contacts/birthdays'
import {
  daySentences,
  doneThings,
  EVENING,
  firstTomorrow,
  forToday,
  greeting,
  isCarriedOver,
  LATE,
  moveLabel,
  stillToCome,
  suggestedOrder,
} from './home/day'
import { BoatsAtSides, Harbour, HarbourBehind } from './home/Harbour'
import { BirthdayLine, DoneLine, Pieces, TomorrowLine } from './home/Lines'
import { Places } from './home/Places'
import { SmallThings, useSmallThings } from './home/SmallThings'
import { StillToCome } from './home/StillToCome'
import { callForNow, effortOf, fitLine, isFixed, moveOthersLabel, planDay, shownOf } from './home/plan'

/** The starting point: the day in a sentence or two, what it still holds, and where to go from here. Each part goes when it
 * has nothing to say. */
export default function HomePage() {
  const qc = useQueryClient()
  const { modules } = useModules()
  const brief = useQuery({ queryKey: ['brief'], queryFn: api.brief, refetchOnWindowFocus: true })
  const calendar = useQuery({ queryKey: ['calendar', 'today'], queryFn: api.calendarToday, staleTime: 5 * 60_000 })
  const now = useMinute()
  const { day: today, chosen } = useChosenOrder()
  // From late afternoon the day is looked back on as well as ahead.
  const evening = now.getHours() >= EVENING
  const late = now.getHours() >= LATE
  const open = useQuery({ queryKey: ['tasks', 'open', null], queryFn: () => api.tasks(false) })
  const done = useQuery({ queryKey: ['tasks', 'done', null], queryFn: () => api.tasks(true) })
  const lists = useQuery({ queryKey: ['tasks', 'lists'], queryFn: api.taskLists })
  const small = useSmallThings(today, now)
  const finished = doneToday(done.data ?? [], shoppingName(lists.data))
  const { named } = useDriveNames(finished.tasks.map((t) => t.text))
  const doneSoFar = doneThings(
    finished.tasks,
    finished.shop,
    small.all.flatMap((s) => s.done),
  ).map((d) => ({ ...d, text: named(d.text) }))
  const people = useQuery({ queryKey: BIRTHDAYS, queryFn: api.birthdays, staleTime: 60 * 60_000 })
  const soon = birthdays(people.data ?? [], now)
  const reminders = useQuery({ queryKey: ['reminders', false], queryFn: () => api.reminders(false) })
  const tomorrow = useQuery({
    queryKey: ['calendar', 'tomorrow', today],
    queryFn: api.calendarTomorrow,
    staleTime: 5 * 60_000,
    enabled: evening,
  })
  // Without this, a failed load reads as a day with nothing in it.
  const unloaded = [brief, reminders].find((q) => q.isError && !q.data)

  const refresh = () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: ['brief'] }),
      qc.invalidateQueries({ queryKey: ['tasks'] }),
      qc.invalidateQueries({ queryKey: ['reminders'] }),
      qc.invalidateQueries({ queryKey: ['items'] }),
      qc.invalidateQueries({ queryKey: ['calendar'] }),
      qc.invalidateQueries({ queryKey: ['stats'] }),
      qc.invalidateQueries({ queryKey: BIRTHDAYS }),
      ...small.all.map(({ source }) => qc.invalidateQueries({ queryKey: source.key(today) })),
    ])
  const { ref: scroller, pull, dragging, refreshing } = usePullToRefresh<HTMLDivElement>(refresh)
  const { scrolled, hairline, onScroll } = useScrolledHairline()
  const { ref, main, wide } = useBackdrop()

  // Gone once ticked, at once: a second tap on a repeating task before the refetch would skip its next date.
  const [ticked, setTicked] = useState<Set<string>>(new Set())
  const tickEntry = async (e: TodayEntry) => {
    const key = tickKey(e)
    if (ticked.has(key)) return
    setTicked((s) => new Set(s).add(key))
    const show = () =>
      setTicked((s) => {
        const next = new Set(s)
        next.delete(key)
        return next
      })
    const [text, saving, undo] =
      e.kind === 'task'
        ? [e.task.text, api.tickTask(e.task.id, e.task.due), () => api.untickTask(e.task.id, e.task.due)]
        : [e.reminder.text, api.updateReminder(e.reminder.id, { done: true }), () => api.updateReminder(e.reminder.id, { done: false })]
    sayTicked(qc, { text, saving, undo, onUndo: show })
    try {
      await saving
      refresh()
    } catch (err) {
      showError(err)
      show()
    }
  }
  const openEntry = (e: TodayEntry) => openInside(e.kind === 'task' ? `/tasks?task=${e.task.id}` : `/?item=${e.reminder.item_id}`, true)

  const b = brief.data
  const todayTasks = b?.tasks ?? []
  // Bookings are events: they come with the calendar's events for today, and need no ticking.
  const todos = (reminders.data ?? []).filter((r) => !r.event)
  const todayReminders = todos.filter((r) => daysUntil(r.due) <= 0)

  const events = calendar.data?.events ?? []
  const suggested = suggestedOrder(todayTasks, todayReminders)
  const place = chosen.length ? inChosenOrder(suggested, chosen) : []
  const ordered = chosen.length ? suggested.sort((a, b) => place.indexOf(entryKey(a)) - place.indexOf(entryKey(b))) : suggested
  // Without the calendar there's no saying how full the day is.
  const calendarKnown = !!calendar.data?.connected && !calendar.data.error
  const plan = calendarKnown
    ? planDay(
        ordered.filter((e) => !ticked.has(tickKey(e))),
        effortOf,
        events,
        now,
        today,
        chosen.length > 0,
      )
    : null
  const todayEntries = plan ? plan.order : ordered.filter((e) => !ticked.has(tickKey(e)))
  const carried = todayEntries.filter(isCarriedOver)
  const moving = plan?.others.length ? plan.others : carried.length > 1 ? carried : []
  // Late in the day what doesn't belong to today can wait, in one line that opens to show them.
  const [unfolded, setUnfolded] = useState(false)
  const waiting = late ? todayEntries.filter((e) => !isFixed(effortOf(e), today)) : []
  const listed = waiting.length ? todayEntries.filter((e) => !waiting.includes(e)) : todayEntries
  const moveToTomorrow = async (moving: TodayEntry[]) => {
    const tomorrow = format(addDays(new Date(), 1), 'yyyy-MM-dd')
    const moved = moving.map((e) =>
      e.kind === 'task'
        ? { kind: e.kind, id: e.task.id, due: e.task.due, put_off: e.task.put_off }
        : { kind: e.kind, id: e.reminder.id, due: e.reminder.due, put_off: null },
    )
    const setDue = (m: (typeof moved)[number], due: string, put_off: string | null | undefined) =>
      m.kind === 'task' ? api.updateTask(m.id, { due, put_off }) : api.updateReminder(m.id, { due })
    try {
      await Promise.all(moved.map((m) => setDue(m, tomorrow, m.put_off ?? m.due)))
      await refresh()
      toast(`Moved ${moved.length} to tomorrow`, {
        action: {
          label: 'Undo',
          onClick: () => Promise.all(moved.map((m) => setDue(m, m.due!, m.put_off))).then(refresh, showError),
        },
      })
    } catch (e) {
      showError(e)
      refresh()
    }
  }

  const shown = shownOf(plan)
  const toCome = stillToCome(events, now)
  // Once today holds nothing more, the evening can look to the morning.
  const first = evening && !toCome.length ? firstTomorrow(tomorrow.data?.events ?? [], now) : undefined
  const fits = plan && fitLine(plan, toCome.length > 0)
  const day =
    b && reminders.data && !calendar.isLoading && !(evening && (done.isLoading || small.loading))
      ? daySentences({
          now,
          events,
          calendar: calendarKnown,
          due: todayTasks.length + todayReminders.length,
          done: doneSoFar,
          call: callForNow(todayEntries, toCome, now),
          lines: modules.flatMap((m) => m.homeLine?.(b) ?? []),
        })
      : []

  return (
    <main ref={ref} className={clsx('flex min-w-0 flex-1 flex-col', wide ? OVER_BACKDROP : 'bg-bg')}>
      {wide && <HarbourBehind main={main} now={now} />}
      {wide && <Middle home />}
      <div
        ref={scroller}
        onScroll={onScroll}
        className={clsx(
          'min-h-0 flex-1 overflow-y-auto max-md:scroll-pt-[calc(3.5rem+env(safe-area-inset-top))]',
          wide && 'on-middle relative',
        )}
      >
        {wide && <BoatsAtSides main={main} now={now} events={events} />}
        <PullIndicator pull={pull} dragging={dragging} refreshing={refreshing} />
        {/* Stays at the top as the page scrolls under it, and lies clear over the view until then. */}
        <div
          className={clsx(
            'sticky top-0 z-20 -mb-[calc(3.5rem+env(safe-area-inset-top))] h-[calc(3.5rem+env(safe-area-inset-top))] pt-[calc(0.75rem+env(safe-area-inset-top))] transition-colors md:hidden',
            hairline,
            scrolled && 'bg-bg',
          )}
        >
          <div className="mx-auto flex h-9 max-w-2xl items-center justify-between px-5">
            <MenuButton />
            <SearchButton />
          </div>
        </div>
        <header className={clsx('relative animate-fade', wide ? 'home-view h-38' : 'h-[calc(17.5rem+env(safe-area-inset-top))] md:h-88')}>
          {!wide && <Harbour now={now} events={events} />}
          <div className="relative mx-auto max-w-2xl px-5 pt-[calc(3.5rem+env(safe-area-inset-top))] md:px-8 md:pt-10">
            <p className="text-sm font-medium text-muted">{format(now, 'EEEE d MMMM')}</p>
            <h1 className="mt-0.5 text-[2rem] leading-tight font-bold tracking-[-0.025em] md:text-4xl">{greeting(now.getHours())}</h1>
          </div>
        </header>

        <div className="middle-page mx-auto max-w-2xl space-y-7 px-5 pt-3 pb-[calc(7rem+env(safe-area-inset-bottom))] md:space-y-10 md:px-8 md:pt-6 md:pb-12">
          {day.length > 0 && (
            <p className="animate-enter text-xl leading-snug font-medium tracking-[-0.015em] text-pretty text-muted md:text-2xl md:leading-snug">
              {day.map((sentence, i) => (
                <Fragment key={i}>
                  {i > 0 && ' '}
                  <Pieces of={sentence} />
                </Fragment>
              ))}
            </p>
          )}

          <BackupNotice />

          {unloaded && (
            <p className="flex items-center justify-between gap-3 rounded-2xl bg-panel px-4 py-2.5 text-sm text-muted shadow-card">
              <span>Couldn’t load today.</span>
              <button onClick={() => unloaded.refetch()} className="shrink-0 font-medium text-accent hover:underline">
                Try again
              </button>
            </p>
          )}

          {toCome.length > 0 && <StillToCome events={toCome} now={now} />}

          {listed.length > 0 && (
            <section aria-label="Most important today" className="animate-enter [animation-delay:60ms]">
              <h2 className="mb-1 text-sm text-muted">{[forToday(listed), waiting.length ? null : fits].filter(Boolean).join('. ')}</h2>
              <MostImportant
                entries={listed}
                shown={waiting.length ? undefined : shown}
                onTick={tickEntry}
                onOpen={openEntry}
                action={
                  !waiting.length &&
                  moving.length > 0 && (
                    <button
                      {...row()}
                      onClick={() => void moveToTomorrow(moving)}
                      className="press py-2.5 text-sm text-muted hover:text-ink"
                    >
                      {moving === carried ? moveLabel(carried, todayEntries) : moveOthersLabel(plan!)}
                    </button>
                  )
                }
              />
            </section>
          )}

          {waiting.length > 0 && (
            <section aria-label="Can wait" className="animate-enter [animation-delay:60ms]">
              <p className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1.5 text-[0.9375rem] text-muted">
                <span>
                  <button
                    {...row()}
                    onClick={() => setUnfolded(!unfolded)}
                    aria-expanded={unfolded}
                    className="tap font-medium text-ink hover:text-accent"
                  >
                    {plural(waiting.length, 'task')}
                  </button>{' '}
                  can wait.
                </span>
                <button
                  {...row()}
                  onClick={() => void moveToTomorrow(waiting)}
                  className="press tap text-sm font-medium text-accent hover:underline"
                >
                  Move {waiting.length === 1 ? 'it' : 'them'} to tomorrow
                </button>
              </p>
              {unfolded && (
                <div className="animate-enter pt-2">
                  <MostImportant entries={waiting} shown={waiting.length} onTick={tickEntry} onOpen={openEntry} />
                </div>
              )}
            </section>
          )}

          {small.all.map(
            ({ source, toDo }) => toDo.length > 0 && <SmallThings key={source.to} source={source} things={toDo} day={today} />,
          )}

          {(soon.length > 0 || first || (!evening && doneSoFar.length > 0)) && (
            <div className="animate-enter space-y-3.5 [animation-delay:100ms]">
              {soon.map((b) => (
                <BirthdayLine key={b.person.id} birthday={b} tasks={open.data && done.data && [...open.data, ...done.data]} now={now} />
              ))}
              {first && <TomorrowLine first={first} />}
              {!evening && doneSoFar.length > 0 && <DoneLine done={doneSoFar} />}
            </div>
          )}

          <div className="animate-enter pt-3 [animation-delay:120ms]">
            <Places />
          </div>

          <SetupProgress />
          <ClaudeNotice />
        </div>
      </div>
    </main>
  )
}

/** Which day's it is too: a repeating one comes round again. */
const tickKey = (e: TodayEntry) => `${entryKey(e)} ${dueOf(e)}`

/** The time, kept up to the minute. */
function useMinute(): Date {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 60_000)
    return () => clearInterval(timer)
  }, [])
  return now
}
