import { useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { addDays, differenceInCalendarDays, format, parseISO } from 'date-fns'
import { ArrowUp, CalendarDays, ChevronLeft, ChevronRight, Luggage, Plus } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import type { CalendarEvent } from '@/api'
import Loading from '@/components/Loading'
import Tabs from '@/components/Tabs'
import { useAddHere } from '@/lib/addHere'
import * as haptics from '@/lib/haptics'
import { useScrolledHairline } from '@/lib/scrolled'
import { useRefreshOnNewDay } from '@/lib/today'
import { letterFor } from '@/lib/shortcuts'
import { dialogOpen, plainKey, takesText, useKeydown } from '@/lib/useKeydown'
import { api, type Day, type Days, type Part, type Scope } from './api'
import { useChanges } from './changes'
import Confirm, { asks } from './Confirm'
import DaySwipe from './DaySwipe'
import { knownDays } from './offline'
import EventForm, { type Draft } from './EventForm'
import { useMoved } from './moved'
import { weekLine } from './shape'
import { Middle, OVER_BACKDROP, useBackdrop } from '@/components/Backdrop'
import PageHeader, { HeaderButton } from '@/components/PageHeader'
import { DAYS_BEFORE, WEEKS, dayName, hhmm, iso, monday, sameMonth } from './dates'
import { DayView } from './Day'
import { Legend, Weeks } from './Month'
import { Ridge, RidgeBehind } from './Ridge'
import { WeekRibbons } from './Timeline'
import Upcoming from './Upcoming'
import type { Span } from './useDragEvent'
import { whenOf } from './words'
import { showError } from '@/lib/showError'
import { arrowRow, isArrow, onRow } from '@/lib/rows'

const VIEWS = ['upcoming', 'day', 'week', 'month'] as const
type View = (typeof VIEWS)[number]

/** The day a step in the history opened, if it did. */
const dayIn = (state: unknown) => (state as { day?: string } | null)?.day

/**
 * The calendar as weather rather than a grid of boxes: what's coming as one list, a day as a timeline that names its
 * free time, a week as seven ribbons, and six weeks of days shaded by how full they are. A day or an evening can be
 * kept clear.
 * It always opens on Upcoming, whatever was showing when it was left.
 */
export default function CalendarPage() {
  const { hairline, onScroll } = useScrolledHairline()
  const { ref, main, wide } = useBackdrop()
  const qc = useQueryClient()
  const [now, setNow] = useState(() => new Date())
  const today = iso(now)
  const location = useLocation()
  const opened = dayIn(location.state)
  // Coming back to a day that was opened shows that day; anything else starts on Upcoming.
  const [view, setView] = useState<View>(opened ? 'day' : 'upcoming')
  const [selected, setSelected] = useState(view === 'day' ? opened! : today)
  const [adding, setAdding] = useState<Draft | null>(null)
  const [far, setFar] = useState(false)
  const navigate = useNavigate()
  // One changed while it's open over the calendar may have gone to another day, which then shows.
  useMoved((d) => {
    if (view !== 'upcoming') setSelected(d)
  })
  const changes = useChanges()
  /** An event dragged to a new time that has something to ask first. */
  const [moving, setMoving] = useState<{ event: CalendarEvent; day: string; to: Span } | null>(null)
  const body = useRef<HTMLDivElement>(null)
  const dayRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 60_000)
    return () => clearInterval(t)
  }, [])

  // An app left on the calendar overnight, or put away and opened again another day, starts afresh too.
  useRefreshOnNewDay(() => {
    const at = new Date()
    setNow(at)
    setSelected(iso(at))
    setView('upcoming')
  })

  // Month pages are six-week blocks counted from this week, so they don't jump as the selected day moves.
  const home = monday(now)
  const page = Math.floor(differenceInCalendarDays(monday(parseISO(selected)), home) / (WEEKS * 7))
  // The day view loads the days either side of the selected one too, so a swipe has its neighbours ready, and
  // keeps showing what it has while the next window loads.
  const start =
    view === 'month'
      ? iso(addDays(home, page * WEEKS * 7))
      : view === 'day'
        ? iso(addDays(parseISO(selected), -DAYS_BEFORE))
        : iso(monday(parseISO(selected)))
  const count = view === 'month' ? WEEKS * 7 : 7
  const days = useQuery({
    queryKey: ['calendar', 'days', start, count],
    queryFn: () => api.days(start, count),
    enabled: view !== 'upcoming',
    placeholderData: (prev: Days | undefined) => knownDays(qc, start, count) ?? (view === 'day' ? prev : undefined),
  })
  // The week line looks a week ahead from today, whatever is on screen.
  const ahead = useQuery({
    queryKey: ['calendar', 'days', today, 7],
    queryFn: () => api.days(today, 7),
    staleTime: 60_000,
    placeholderData: () => knownDays(qc, today, 7),
  })

  const failed = ahead.isError && !ahead.data

  const shown = days.data?.days ?? []
  const byDay = new Map(shown.map((d) => [d.day, d]))
  const day = byDay.get(selected)
  const connected = days.data?.connected ?? ahead.data?.connected
  const refresh = () => qc.invalidateQueries({ queryKey: ['calendar'] })
  const add = connected
    ? (on: string, at: string | null = null) => {
        haptics.press()
        setAdding({ day: on, at })
      }
    : undefined

  const floating = useAddHere('Event', connected ? () => setAdding({ day: selected, at: null }) : null)

  const end = iso(addDays(parseISO(start), count - 1))
  const showsToday = view === 'day' ? selected === today : start <= today && today <= end

  // Each view starts at its top: Upcoming can be a long way down when a day is opened from it. Today is the exception,
  // as its hours so far matter least: it starts at the time it is now, once it has loaded.
  const toNow = useRef(false)
  useLayoutEffect(() => {
    const [box, line] = [body.current, body.current?.querySelector('[aria-label="Now"]')]
    if (!toNow.current || view !== 'day' || selected !== today || !day || !box) return
    toNow.current = false
    if (!line) return
    const at = line.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop
    // Already in sight, there is no need to lose what is above it.
    if (at > box.clientHeight * 0.6) box.scrollTop = at - box.clientHeight / 3
  }, [view, selected, today, day])

  const show = (next: View, on = selected) => {
    toNow.current = next === 'day' && on === today
    setView(next)
    setSelected(next === 'upcoming' ? today : on)
    if (body.current) body.current.scrollTop = 0
  }

  /** A day tapped in another view is a step in, so Back returns to that view, where it was. */
  const cameFrom = useRef<{ view: View; selected: string } | null>(null)
  const opening = useRef(false)
  const openDay = (d: string) => {
    if (view !== 'day') {
      cameFrom.current = { view, selected }
      opening.current = true
      navigate(location, { state: { day: d } })
    }
    show('day', d)
  }
  const last = useRef(location)
  useLayoutEffect(() => {
    const before = last.current
    last.current = location
    // Something opened over the calendar, or closed, leaves the view as it is.
    if (before === location || before.search !== location.search) return
    if (opening.current) {
      opening.current = false
      return
    }
    if (opened) show('day', opened)
    else if (dayIn(before.state)) show(cameFrom.current?.view ?? 'upcoming', cameFrom.current?.selected)
  }, [location]) // eslint-disable-line react-hooks/exhaustive-deps

  const smoothly = (): ScrollBehavior => (matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth')
  const toTop = () => body.current?.scrollTo({ top: 0, behavior: smoothly() })

  const pick = (d: string) => {
    setSelected(d)
    requestAnimationFrame(() =>
      dayRef.current?.scrollIntoView({
        block: 'nearest',
        behavior: smoothly(),
      }),
    )
  }

  const step = (by: -1 | 1) => {
    if (view === 'day') return setSelected(iso(addDays(parseISO(selected), by)))
    if (view === 'week') return setSelected(iso(addDays(parseISO(selected), 7 * by)))
    const next = page + by
    setSelected(next === 0 ? today : iso(addDays(home, next * WEEKS * 7)))
  }

  /** The view beside this one, in the order of the tabs. */
  const turn = (by: -1 | 1) => {
    const next = VIEWS[VIEWS.indexOf(view) + by]
    if (next) show(next)
    // Past the ends, to the sidebar or a page beside this one.
    else arrowRow(by < 0 ? 'ArrowLeft' : 'ArrowRight')
  }

  // As in Google Calendar, where it has a key for it.
  useKeydown((e) => {
    if (e.repeat || dialogOpen()) return
    const letter = letterFor(e, 'calendar', 'tudwm')
    const shifted = e.shiftKey && !e.metaKey && !e.ctrlKey && !e.altKey && !takesText(e.target)
    const run = {
      t: () => (view === 'upcoming' ? toTop() : show(view, today)),
      u: () => show('upcoming'),
      d: () => show('day'),
      w: () => show('week'),
      m: () => show('month'),
      ArrowLeft: () => turn(-1),
      ArrowRight: () => turn(1),
      'Shift ArrowLeft': () => view !== 'upcoming' && step(-1),
      'Shift ArrowRight': () => view !== 'upcoming' && step(1),
    }[letter ?? (plainKey(e) ? e.key : shifted ? `Shift ${e.key}` : '')]
    if (!run) return
    e.preventDefault()
    // With an event picked, the arrows go to one beside it first. A day picked in Month keeps them, to the end of its week.
    const picked = isArrow(e.key) && !shifted && (arrowRow(e.key, true) || (view === 'month' && onRow()))
    if (!picked) run()
  })

  const keepClear = async (on: string, part: Part, clear: boolean) => {
    const patch = (d: Day) =>
      d.day === on
        ? {
            ...d,
            clear: clear ? [...d.clear, part] : d.clear.filter((p) => p !== part),
          }
        : d
    qc.setQueriesData<{ days: Day[] }>({ queryKey: ['calendar', 'days'] }, (data) => data && { ...data, days: data.days.map(patch) })
    try {
      await api.setClear(on, part, clear)
    } catch (e) {
      showError(e)
    }
    refresh()
  }

  const move = async ({ event: e, day: on, to }: NonNullable<typeof moving>, scope: Scope = 'this', tell = false) => {
    const at = (minutes: number) => new Date(parseISO(on).setMinutes(minutes))
    const was = whenOf(e)
    const span = { start: at(to.from).toISOString(), end: at(to.to).toISOString() }
    const done = await changes.move(e, span, { day: on, at: hhmm(to.from), minutes: to.to - to.from }, scope, tell)
    // A series split or moved whole can't be put back by moving one of it.
    if (done && scope === 'this')
      toast(`${e.title} is now ${hhmm(to.from)} to ${hhmm(to.to)}`, {
        action: { label: 'Undo', onClick: () => void changes.move(e, { start: e.start, end: e.end }, was, 'this', tell) },
      })
  }

  const dayPane = (by: -1 | 0 | 1) => {
    const d = byDay.get(iso(addDays(parseISO(selected), by)))
    return d
      ? {
          key: d.day,
          node: (
            <DayView
              day={d}
              now={now}
              timeline
              onAdd={add}
              onTick={refresh}
              onKeepClear={(part, clear) => keepClear(d.day, part, clear)}
              onMove={(event, to) => {
                const drag = { event, day: d.day, to }
                if (asks(event)) setMoving(drag)
                else void move(drag)
              }}
            />
          ),
        }
      : null
  }

  const range =
    view === 'day'
      ? `${dayName(selected)}, ${format(parseISO(selected), 'd MMMM')}`
      : view === 'week'
        ? sameMonth(start, end)
          ? `${format(parseISO(start), 'd')} – ${format(parseISO(end), 'd MMMM')}`
          : `${format(parseISO(start), 'd MMM')} – ${format(parseISO(end), 'd MMM')}`
        : `${format(parseISO(start), 'd MMM')} – ${format(parseISO(end), 'd MMM')}`
  const unit = view === 'day' ? 'day' : view === 'week' ? 'week' : 'weeks'

  return (
    <main ref={ref} className={clsx('flex min-w-0 flex-1 flex-col', wide ? OVER_BACKDROP : 'bg-bg')}>
      {wide && <RidgeBehind main={main} days={ahead.data?.days ?? []} />}
      <PageHeader
        clear={wide}
        title="Calendar"
        icon={CalendarDays}
        ground="bg"
        hairline={hairline}
        actions={
          <>
            {view === 'upcoming' && far && (
              <span className="animate-fade">
                <HeaderButton icon={ArrowUp} label="Today" title="Back to today" onClick={toTop} />
              </span>
            )}
            <HeaderButton icon={Luggage} title="Trips" onClick={() => navigate('/trips')} />
            {add && !floating && <HeaderButton icon={Plus} label="New event" title="New event (N)" onClick={() => add(selected)} />}
          </>
        }
      />

      {wide && <Middle />}
      <div
        ref={body}
        className={clsx('min-h-0 flex-1 overflow-y-auto', wide && 'on-middle relative')}
        onScroll={(e) => {
          onScroll(e)
          setFar(e.currentTarget.scrollTop > e.currentTarget.clientHeight)
        }}
      >
        <div className="middle-page mx-auto w-full max-w-2xl px-4 pt-2 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pt-6 md:pb-8">
          <p className="min-h-7 animate-enter text-lg font-medium text-balance text-ink">{ahead.data ? weekLine(ahead.data.days) : ''}</p>

          <div className={clsx('mt-3 mb-5', !failed && (wide ? 'h-[4.1rem]' : 'h-[5.5rem]'))}>
            {ahead.data && <Ridge days={ahead.data.days} behind={wide} selected={view === 'day' ? selected : undefined} onOpen={openDay} />}
          </div>

          {connected === false && (
            <p className="mt-2 text-sm text-muted">
              Only tasks and reminders show here.{' '}
              <Link
                to="/settings?tab=connections"
                className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
              >
                Connect Google Calendar
              </Link>{' '}
              to see your events too.
            </p>
          )}
          {(view === 'upcoming' ? ahead : days).data?.error && (
            <p className="mt-2 text-sm text-muted">
              {(view === 'upcoming' ? ahead : days).data?.kept
                ? 'Couldn’t reach Google Calendar, so recent changes may be missing.'
                : 'Couldn’t reach Google Calendar, so only tasks and reminders show.'}
            </p>
          )}

          {adding && (
            <EventForm
              draft={adding}
              onClose={() => setAdding(null)}
              onSaved={(d) => {
                if (view !== 'upcoming') setSelected(d)
              }}
            />
          )}
          {moving && (
            <Confirm
              event={moving.event}
              title={`Move “${moving.event.title}” to ${hhmm(moving.to.from)}?`}
              action="Move"
              onClose={() => setMoving(null)}
              onConfirm={async (scope, tell) => {
                await move(moving, scope, tell)
                setMoving(null)
              }}
            />
          )}

          <div className="mt-4 animate-enter [animation-delay:60ms]">
            <Tabs
              label="View"
              current={view}
              tabs={[
                {
                  key: 'upcoming',
                  label: 'Upcoming',
                  go: () => show('upcoming'),
                },
                { key: 'day', label: 'Day', go: () => show('day') },
                { key: 'week', label: 'Week', go: () => show('week') },
                { key: 'month', label: 'Month', go: () => show('month') },
              ]}
            />
          </div>

          {view === 'upcoming' ? (
            <Upcoming now={now} onAdd={add} onTick={refresh} onOpenDay={openDay} />
          ) : (
            <section className="mt-3 animate-enter rounded-2xl bg-panel p-4 shadow-card [animation-delay:80ms]">
              <div className="mb-3 flex items-center gap-1">
                <h2 className="truncate text-sm font-semibold">{range}</h2>
                {!showsToday && (
                  <button
                    onClick={() => (view === 'day' ? show('day', today) : setSelected(today))}
                    className="press ml-2 shrink-0 rounded-full px-2 py-0.5 text-xs font-medium text-accent hover:bg-accent-soft"
                  >
                    Today
                  </button>
                )}
                <button
                  onClick={() => step(-1)}
                  aria-label={`Previous ${unit}`}
                  className="tap press ml-auto grid size-7 shrink-0 place-items-center rounded-full text-muted hover:bg-raised hover:text-ink"
                >
                  <ChevronLeft size={16} />
                </button>
                <button
                  onClick={() => step(1)}
                  aria-label={`Next ${unit}`}
                  className="tap press grid size-7 shrink-0 place-items-center rounded-full text-muted hover:bg-raised hover:text-ink"
                >
                  <ChevronRight size={16} />
                </button>
              </div>
              {view === 'month' && (
                <>
                  <Weeks start={start} byDay={byDay} today={today} selected={selected} loading={days.isLoading} onPick={pick} />
                  <Legend />
                </>
              )}
              {view === 'week' &&
                (days.data ? (
                  <WeekRibbons key={start} days={shown} now={now} onAdd={add} onPick={openDay} />
                ) : (
                  <Loading query={days} what="this week" rows={4} />
                ))}
              {view === 'day' &&
                (day ? (
                  <DaySwipe
                    prev={dayPane(-1)}
                    current={dayPane(0)!}
                    next={dayPane(1)}
                    onStep={(by) => setSelected(iso(addDays(parseISO(selected), by)))}
                  />
                ) : (
                  <Loading query={days} what="this day" />
                ))}
            </section>
          )}

          {view === 'month' && (
            <div ref={dayRef} className="scroll-mb-24">
              {day ? (
                <DayView
                  key={selected}
                  day={day}
                  now={now}
                  onAdd={add}
                  onTick={refresh}
                  onKeepClear={(part, clear) => keepClear(day.day, part, clear)}
                />
              ) : (
                <Loading query={days} what="this month" className="mt-6" />
              )}
            </div>
          )}
        </div>
      </div>
    </main>
  )
}
