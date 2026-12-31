import { differenceInCalendarDays, isSameYear } from 'date-fns'

/** About five months: nearer than that, a day and a month can only mean one date. */
const NEAR = 150

/** Whether a date has to say its year. One of another year does, unless it's near: on 2 January, "30 Dec" was last week. */
export const saysYear = (d: Date, now = new Date()) => !isSameYear(d, now) && Math.abs(differenceInCalendarDays(d, now)) > NEAR
