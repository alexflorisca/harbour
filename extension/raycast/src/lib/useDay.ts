import { useCachedPromise } from '@raycast/utils'
import { api, during } from './harbour'
import type { Habit, Part, Thing } from './types'
import { isoDay, monday, shorten } from './words'

/** Habits with their ticks since Monday, unless they are turned off in Harbour. */
export async function habitsInUse(since: string): Promise<Habit[]> {
  const { modules_off } = await api.about()
  return modules_off.includes('habits') ? [] : api.habits(since)
}

/** The habit as it will be once the server has heard. */
export function ticked(h: Habit, day: string, part: Part | null, done: boolean): Habit {
  const parts = h.time.split(',').filter((t) => t !== 'any' && t) as Part[]
  const was = h.days.includes(day) ? parts : (h.parts?.[day] ?? [])
  const now = part ? (done ? [...new Set([...was, part])] : was.filter((p) => p !== part)) : []
  const whole = part ? parts.every((p) => now.includes(p)) : done
  const days = h.days.filter((d) => d !== day)
  return {
    ...h,
    days: whole ? [...days, day] : days,
    parts: { ...h.parts, [day]: whole ? [] : now },
  }
}

export function useHabits(today: string) {
  const { data, mutate, error, isLoading, revalidate } = useCachedPromise(habitsInUse, [monday()], { keepPreviousData: true })
  const send = (h: Habit, part: Part | null, done: boolean) =>
    mutate(api.setHabit(h.id, today, done, part ?? undefined), {
      optimisticUpdate: (all) => (all ?? []).map((x) => (x.id === h.id ? ticked(x, today, part, done) : x)),
    })
  const setHabit = (h: Habit, part: Part | null, done: boolean) =>
    during(
      'Saving',
      done ? `Done: ${h.name}` : `Not done: ${h.name}`,
      () => send(h, part, done),
      () => send(h, part, !done),
    )
  return {
    habits: data ?? [],
    setHabit,
    error: data ? undefined : error,
    isLoading,
    revalidate,
  }
}

/** Today's events, what there is to do in Home's order, and habits. */
export function useDay() {
  const today = isoDay()
  const calendar = useCachedPromise(api.days, [today, 1], {
    keepPreviousData: true,
  })
  const todo = useCachedPromise(api.today, [today], { keepPreviousData: true })
  const { habits, setHabit, ...h } = useHabits(today)
  const day = todo.data?.days[today]

  const tick = (t: Thing) =>
    during(
      `Ticking off “${shorten(t.text, 40)}”`,
      'Done',
      () =>
        todo.mutate(api.tick(t.key, true, t.due), {
          optimisticUpdate: (d) => {
            if (!d?.days[today]) return d
            const { count, things } = d.days[today]
            return {
              ...d,
              days: {
                ...d.days,
                [today]: {
                  count: count - 1,
                  things: things.filter((x) => x.key !== t.key),
                },
              },
            }
          },
        }),
      async () => {
        await api.tick(t.key, false, t.due)
        await todo.revalidate()
      },
    )

  return {
    today,
    events: calendar.data?.days.find((d) => d.day === today)?.events ?? [],
    calendarError: calendar.data?.error,
    things: day?.things ?? [],
    count: day?.count ?? 0,
    tick,
    habits,
    setHabit,
    error: todo.data ? undefined : todo.error,
    isLoading: calendar.isLoading || todo.isLoading || h.isLoading,
    reload: () => {
      void calendar.revalidate()
      void todo.revalidate()
    },
  }
}
