export type Light = 'dawn' | 'day' | 'dusk' | 'night'

/** The light a harbour picture is drawn in at an hour of the day: `data-light` on `.harbour` in index.css. */
export function lightAt(hour: number): Light {
  if (hour >= 5 && hour < 9) return 'dawn'
  if (hour >= 9 && hour < 17) return 'day'
  if (hour >= 17 && hour < 20) return 'dusk'
  return 'night'
}

/** The hours a harbour's horizon spans, from its left edge to its right. */
const FIRST_HOUR = 6
const LAST_HOUR = 22

const hourOf = (time: Date) => time.getHours() + time.getMinutes() / 60

/** How far along the horizon a time sits, from 0 at its left edge to 1 at its right. */
export const along = (time: Date) => Math.min(1, Math.max(0, (hourOf(time) - FIRST_HOUR) / (LAST_HOUR - FIRST_HOUR)))

/** How high the sun stands, from 0 to 1: up from the water at six, highest at one, and down to it again by eight. */
export const sunHeight = (time: Date) => Math.max(0, Math.sin((Math.PI * (hourOf(time) - 5.5)) / 14.5))
