import { expect, it } from 'vitest'
import type { Contact, Task } from '../../api'
import { contactPage } from '../../lib/people'
import type { Birthday } from '../contacts/birthdays'
import { isPlanned, presentFor } from './present'

const now = new Date('2026-12-30T09:00:00')
const priya = (days: number): Birthday => ({
  person: { id: 'c1', given: 'Priya', name: 'Priya Example' } as Contact,
  when: 'on Sunday',
  days,
})

it('plans a present two days ahead, and never for a day gone by', () => {
  expect(presentFor(priya(4), now)).toEqual({ text: 'Get a present for @Priya Example', due: '2027-01-01' })
  expect(presentFor(priya(1), now).due).toBe('2026-12-30')
})

it('knows a present is planned, whoever wrote the task, but not last year’s or another task about them', () => {
  const task = (text: string, more: Partial<Task> = {}) => [{ text, created_at: '2026-12-29T10:00:00Z', ...more } as Task]
  const planned = (tasks: Task[]) => isPlanned(priya(4), tasks, now)
  expect(planned(task(presentFor(priya(4), now).text))).toBe(true)
  expect(planned(task('Buy Priya a card', { mentions: [{ start: 4, end: 9, to: contactPage('c1') }] }))).toBe(true)
  expect(planned(task('Buy a card'))).toBe(false)
  expect(planned(task('Ring @Priya Example'))).toBe(false)
  expect(planned(task(presentFor(priya(4), now).text, { created_at: '2025-12-29T10:00:00Z' }))).toBe(false)
})
