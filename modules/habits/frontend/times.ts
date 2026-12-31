import type { Habit } from './api'

/** When in the day a habit is for. `any` is a choice too: no particular time. */
export type Part = 'morning' | 'afternoon' | 'evening'
export type Time = Part | 'any'

export const TIMES: Time[] = ['morning', 'afternoon', 'evening', 'any']

export const TIME_LABEL: Record<Time, string> = {
  morning: 'Morning',
  afternoon: 'Afternoon',
  evening: 'Evening',
  any: 'Any time',
}

/** Words that place a habit in the day, in its cue or its name. The latest first: "after dinner, before bed". */
const WORDS: [Time, RegExp][] = [
  ['evening', /\b(evenings?|nights?|tonight|bed(time)?|sleep|dinner|supper|sunset)\b/i],
  ['afternoon', /\b(afternoons?|lunch(time)?|midday|noon|(after|finish(ing)?|home from) (work|school))\b/i],
  ['morning', /\b(mornings?|breakfast|wak(e|ing)( up)?|get(ting)? up|out of bed|coffee|kettle|sunrise|before work)\b/i],
]

/** The time a habit's own words suggest: its cue first, since that is what it follows, then its name. */
export function guessTime(cue: string, name: string): Time {
  for (const text of [cue, name]) {
    // Getting out of bed is the start of the day, not the end of it.
    const said = text.replace(/\bout of bed\b/i, 'waking')
    const found = WORDS.find(([, words]) => words.test(said))
    if (found) return found[0]
  }
  return 'any'
}

/** The times a habit's `time` names, in the day's order. */
export const chosenTimes = (time: string): Time[] => TIMES.filter((t) => time.split(',').includes(t))

/** When in the day a habit is done: at each time chosen, or else the one its words suggest. */
export const timesOf = (h: Pick<Habit, 'time' | 'cue' | 'name'>): Time[] =>
  h.time ? chosenTimes(h.time) : [guessTime(h.cue, h.name)]

/** Tapping a time in the form: times add up, while "any" stands alone and is what's left when none is chosen. */
export function toggleTime(times: Time[], t: Time): Time[] {
  if (t === 'any') return ['any']
  const next = TIMES.filter((x) => x !== 'any' && (x === t) !== times.includes(x))
  return next.length ? next : ['any']
}

/** The days a habit was done at one of its times. */
export const daysAt = (h: Habit, time: Time): string[] => [
  ...h.days,
  ...Object.keys(h.parts ?? {}).filter((day) => (h.parts![day] as Time[]).includes(time)),
]

/** A habit with one of its times ticked or unticked, as the server will have it: a day counts once all are done. */
export function tick(h: Habit, day: string, time: Time, done: boolean): Habit {
  const times = timesOf(h)
  const { [day]: some = [], ...parts } = h.parts ?? {}
  const was = h.days.includes(day)
  const others = (was ? times : some).filter((t) => t !== time)
  const now = done ? [...others, time] : others
  const whole = times.every((t) => now.includes(t))
  return {
    ...h,
    days: whole === was ? h.days : whole ? [...h.days, day].sort() : h.days.filter((d) => d !== day),
    parts: whole || !now.length ? parts : { ...parts, [day]: now as Part[] },
    total: h.total + Number(whole) - Number(was),
  }
}

/** Whether a cue has its own word for when: "before bed", but not "my morning coffee". */
export const saysWhen = (cue: string) =>
  /^(after|before|when|while|once|during|with|by|from|until|around|between|at|on|in|as|every|each|first)\b/i.test(cue)

/** A cue as the row says it: "After my morning coffee", or as written when it has its own word for when. */
export const cueLine = (cue: string) =>
  saysWhen(cue)
    ? cue.charAt(0).toUpperCase() + cue.slice(1)
    : `After ${cue}`

/** Habits in the order the day goes, one with several times under each of them, leaving out times with none. */
export const byTime = (habits: Habit[]) =>
  TIMES.map((time) => ({ time, habits: habits.filter((h) => timesOf(h).includes(time)) })).filter((g) => g.habits.length)

/** What today comes to, in a line. `all` has a habit once for each of its times, and `left` those still to do; one a few days a week is enough once it has had them. */
export function todayLine(all: Habit[], left: Habit[]): string {
  if (!left.length) return 'All done for today.'
  if (left.length === all.length) {
    const habits = new Set(all.map((h) => h.id)).size
    return habits === 1 ? 'One habit for today.' : `${habits} habits for today.`
  }
  return left.length === 1 ? `Just “${left[0].name}” left today.` : `${left.length} left today.`
}
