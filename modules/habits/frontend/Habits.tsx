import clsx from 'clsx'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { parseISO } from 'date-fns'
import { Plus, Sprout } from 'lucide-react'
import { useRef, useState } from 'react'
import { toast } from 'sonner'
import { EmptyState } from '@/components/EmptyState'
import Loading from '@/components/Loading'
import { useAddHere } from '@/lib/addHere'
import { ask } from '@/lib/ask'
import { useScrolledHairline } from '@/lib/scrolled'
import { useToday } from '@/lib/today'
import { api, type Habit, type HabitFields } from './api'
import { Middle, OVER_BACKDROP, useBackdrop } from '@/components/Backdrop'
import PageHeader, { HeaderButton } from '@/components/PageHeader'
import { useAsked } from '@/lib/search'
import { showError } from '@/lib/showError'
import Card from '@/components/Card'
import { HabitRow } from './HabitRow'
import { firstDay } from './progress'
import { Island, IslandBehind } from './Island'
import { HabitForm } from './HabitForm'
import { byTime, daysAt, tick, TIME_LABEL, timesOf, todayLine, type Time } from './times'

/**
 * Habits as the research on forming them suggests: each tied to something already done, ticked by hand, no streak
 * to lose, a missed day changing nothing, and a few days a week counting as much as every day.
 */
export default function HabitsPage() {
  const { hairline, onScroll } = useScrolledHairline()
  const { ref, main, wide } = useBackdrop()
  const qc = useQueryClient()
  // Follows the clock, so a page left open overnight ticks the new day, not yesterday.
  const today = useToday()
  const since = firstDay(parseISO(today))
  const key = ['habits', since]
  const habits = useQuery({ queryKey: key, queryFn: () => api.habits(since) })
  const scroller = useRef<HTMLDivElement>(null)
  const [adding, setAdding] = useState(false)
  // The row open, by habit and time: one done several times a day has a row for each.
  const [openRow, setOpenRow] = useState<string | null>(null)

  const refresh = () => qc.invalidateQueries({ queryKey: ['habits'] })

  const setDay = async (h: Habit, day: string, time: Time) => {
    const done = !daysAt(h, time).includes(day)
    // A list already on its way would show it as it was.
    await qc.cancelQueries({ queryKey: key })
    qc.setQueryData<Habit[]>(key, (list) => list?.map((x) => (x.id === h.id ? tick(x, day, time, done) : x)))
    try {
      await api.setHabitDay(h.id, day, done, time === 'any' ? undefined : time)
    } catch (e) {
      showError(e)
      refresh()
    }
  }

  const add = async (fields: HabitFields) => {
    await api.addHabit(fields)
    setAdding(false)
    refresh()
  }

  const save = async (h: Habit, fields: HabitFields) => {
    await api.updateHabit(h.id, fields)
    // A time added to a habit already done today is still to do; what was done stays under the time it had.
    const before = timesOf(h)
    const after = timesOf(fields)
    const same = after.filter((t) => before.includes(t))
    const kept = same.length ? same : after.slice(0, 1)
    if (after.length > 1 && h.days.includes(today))
      for (const t of after) if (!kept.includes(t) && t !== 'any') await api.setHabitDay(h.id, today, false, t)
    refresh()
  }

  const stop = async (h: Habit) => {
    try {
      await api.updateHabit(h.id, { archived: true })
    } catch (e) {
      return showError(e)
    }
    setOpenRow(null)
    refresh()
    toast(`Stopped tracking “${h.name}”`, {
      action: {
        label: 'Undo',
        onClick: () => api.updateHabit(h.id, { archived: false }).then(refresh, showError),
      },
    })
  }

  const remove = async (h: Habit) => {
    const yes = await ask({
      title: `Delete “${h.name}”?`,
      body:
        h.total || Object.keys(h.parts ?? {}).length
          ? 'The days you ticked will be deleted too, for good. Stop tracking keeps them.'
          : 'You haven’t ticked it yet, so nothing else goes with it.',
      action: 'Delete',
      danger: true,
    })
    if (!yes) return
    try {
      await api.deleteHabit(h.id)
      setOpenRow(null)
      qc.setQueryData<Habit[]>(key, (l) => l?.filter((x) => x.id !== h.id))
    } catch (e) {
      showError(e)
    }
    refresh()
  }

  const floating = useAddHere('Habit', () => setAdding(true))
  const list = habits.data ?? []
  // Asked for by search: its first row opens.
  useAsked('habit', !!habits.data, (id) => {
    const h = list.find((x) => x.id === id)
    if (!h) return
    setOpenRow(`${id} ${timesOf(h)[0]}`)
    requestAnimationFrame(() => document.querySelector(`[data-habit="${id}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' }))
  })
  const groups = byTime(list)
  const rows = groups.flatMap(({ time, habits }) => habits.map((h) => ({ h, days: daysAt(h, time) })))
  const left = rows.filter(({ h, days }) => !days.includes(today) && (h.per_week === 7 || days.filter((d) => d >= since).length < h.per_week))

  return (
    <main ref={ref} className={clsx('flex min-w-0 flex-1 flex-col', wide ? OVER_BACKDROP : 'bg-bg')}>
      {wide && <IslandBehind main={main} habits={list} today={today} />}
      <PageHeader
        clear={wide}
        title="Habits"
        icon={Sprout}
        ground="bg"
        hairline={hairline}
        actions={list.length > 0 && !floating && <HeaderButton icon={Plus} label="New habit" onClick={() => setAdding(true)} />}
      />

      {wide && <Middle />}
      <div ref={scroller} className={clsx('min-h-0 flex-1 overflow-y-auto', wide && 'on-middle relative')} onScroll={onScroll}>
        {!wide && list.length > 0 && <Island habits={list} today={today} />}
        {/* Holds the picture's place, so what's under it doesn't move when it comes. */}
        {!wide && habits.isLoading && <div className="h-36" />}
        <div className="middle-page mx-auto w-full max-w-2xl px-4 pt-2 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pt-6 md:pb-8">
          {list.length > 0 && <p className="mb-4 animate-enter px-1 text-lg font-medium">{todayLine(rows.map((r) => r.h), left.map((r) => r.h))}</p>}

          <Loading query={habits} what="your habits" />

          {habits.data && !list.length && (
            <EmptyState
              scene="island"
              title="No habits yet"
              action={
                <button
                  onClick={() => setAdding(true)}
                  className="btn-primary"
                >
                  <Plus size={15} /> New habit
                </button>
              }
            >
              Pick something small and tie it to what you already do: after coffee, after brushing your teeth.
            </EmptyState>
          )}

          {groups.map(({ time, habits }) => (
            <section key={time}>
              {/* With no times to tell apart, there's nothing for a heading to say. */}
              {(groups.length > 1 || time !== 'any') && <h2 className="group-label mt-5 mb-1.5 px-1">{TIME_LABEL[time]}</h2>}
              <Card className="py-0!">
                <ul className="divide-y divide-line/60">
                  {habits.map((h) => (
                    <HabitRow
                      key={h.id}
                      habit={h}
                      today={today}
                      time={time}
                      open={openRow === `${h.id} ${time}`}
                      onToggleOpen={() => setOpenRow((o) => (o === `${h.id} ${time}` ? null : `${h.id} ${time}`))}
                      onDay={(day) => setDay(h, day, time)}
                      onSave={(fields) => save(h, fields)}
                      onStop={() => stop(h)}
                      onDelete={() => remove(h)}
                    />
                  ))}
                </ul>
              </Card>
            </section>
          ))}

          {list.length > 0 && (
            <p className="mt-8 text-center text-xs text-faint">A missed day changes nothing. Tap a habit to fill in a past day or see it over time.</p>
          )}
        </div>
      </div>
      {adding && <HabitForm onSave={add} onCancel={() => setAdding(false)} />}
    </main>
  )
}
