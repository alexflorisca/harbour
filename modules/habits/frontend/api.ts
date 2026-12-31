import { json, query, request } from '@/api'
import { sendOrKeep } from '@/offline/outbox'
import type { Part } from './times'

export interface HabitFields {
  name: string
  /** What it follows: "my morning coffee". */
  cue: string
  /** Days a week aimed for; 7 is every day. */
  per_week: number
  /** The times of day it's for: "morning,evening", or "any". Empty until chosen: the page then goes by its words
   * (`timesOf`). */
  time: string
}

export interface Habit extends HabitFields {
  id: string
  created_at: string
  /** Days done since the date asked for, oldest first. */
  days: string[]
  /** For a habit with several times a day, those ticked on days when not all of them were. */
  parts?: Record<string, Part[]>
  /** Every day ever done, counting those with several times once all are ticked. */
  total: number
  /** The day it was added or first done, whichever is earlier. */
  started: string
  /** How much was done in each week before the date asked for, by its Monday. Missing on one kept on the device from
   * before the server sent it. */
  earlier?: Record<string, number>
}

export const api = {
  habits: (since: string) => request<Habit[]>(`/api/habits${query({ since })}`),
  addHabit: (h: HabitFields) => request<Habit>('/api/habits', json('POST', h)),
  updateHabit: (id: string, changes: Partial<HabitFields> & { archived?: boolean }) =>
    request<Habit>(`/api/habits/${id}`, json('PATCH', changes)),
  deleteHabit: (id: string) => request<void>(`/api/habits/${id}`, { method: 'DELETE' }),
  // The page shows the tick itself, so with no connection there's nothing more to do than keep it.
  setHabitDay: (id: string, day: string, done: boolean, time?: Part) =>
    sendOrKeep<void>({ method: done ? 'PUT' : 'DELETE', path: `/api/habits/${id}/days/${day}${query({ time })}`, what: 'Tick a habit' }, () => {}),
}
