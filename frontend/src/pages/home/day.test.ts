import { addDays, format } from 'date-fns'
import { describe, expect, it } from 'vitest'
import type { CalendarEvent, Reminder, Task } from '../../api'
import { inChosenOrder } from '../../components/MostImportant'
import { eventPage } from '../../lib/events'
import { along } from '../../lib/light'
import {
  besideEvent,
  daySentences,
  doneThings,
  doneWords,
  firstTomorrow,
  forToday,
  moveLabel,
  startOf,
  stillToCome,
  suggestedOrder,
  type Piece,
} from './day'

const day = (n: number) => format(addDays(new Date(), n), 'yyyy-MM-dd')
const task = (id: string, due: number, more: Partial<Task> = {}) => ({ id, due: day(due), priority: 0, parent_id: null, ...more }) as Task
const reminder = (id: string, due: number, more: Partial<Reminder> = {}) => ({ id, due: day(due), ...more }) as Reminder
const ids = (entries: ReturnType<typeof suggestedOrder>) => entries.map((e) => (e.kind === 'task' ? e.task.id : e.reminder.id))

const at = (time: string, on = '2026-12-22') => new Date(`${on}T${time}:00`)
const event = (title: string, start: string, end: string, more: Partial<CalendarEvent> = {}) =>
  ({ id: title, title, all_day: false, start: `2026-12-22T${start}:00`, end: `2026-12-22T${end}:00`, ...more }) as CalendarEvent
const holiday = event('Bank holiday', '00:00', '00:00', { all_day: true })

const read = (pieces: Piece[][]) => pieces.map((s) => s.map((p) => (typeof p === 'string' ? p : p.text)).join(''))
const say = (now: string, more: Partial<Parameters<typeof daySentences>[0]> = {}) =>
  read(daySentences({ now: at(now), events: [], calendar: true, due: 0, done: [], lines: [], ...more }))

describe('Home', () => {
  it('mentions a call there is time for, as part of the day', () => {
    const call = { id: 'c', text: 'Call @Sam Reed.' } as Task
    expect(say('10:00', { events: [event('Dentist', '11:00', '12:00')], due: 1, call })).toContain('You have time now to call Sam Reed.')
  })

  it('puts the highest priority first, and what was carried over first among equals', () => {
    const tasks = [task('none', 0), task('p2', 0, { priority: 2 }), task('late', -1), task('p1', 0, { priority: 1 })]
    expect(ids(suggestedOrder(tasks, [reminder('late reminder', -2), reminder('due', 0)]))).toEqual([
      'p1',
      'p2',
      'late',
      'late reminder',
      'none',
      'due',
    ])
  })

  it('keeps the order the user chose, with something new above what is less important', () => {
    const entries = suggestedOrder(
      [task('a', 0), task('b', 0), task('p2', 0, { priority: 2 }), task('p1', 0, { priority: 1 }), task('new', 0)],
      [],
    )
    expect(inChosenOrder(entries, ['t:b', 't:p2', 't:a'])).toEqual(['t:p1', 't:b', 't:p2', 't:a', 't:new'])
  })
})

describe('what is for today', () => {
  const entries = (tasks: Task[], reminders: Reminder[] = []) => suggestedOrder(tasks, reminders)

  it('says how many there are in all', () => {
    expect(forToday(entries([task('a', 0)]))).toBe('1 task for today')
    expect(forToday(entries([task('a', 0), task('b', -1)], [reminder('r', 0)]))).toBe('3 things for today')
  })

  it('says which would move to tomorrow', () => {
    const late = entries([task('a', -1), task('b', -3)])
    expect(moveLabel(late, late)).toBe('Move 2 tasks to tomorrow')
    expect(moveLabel(late, entries([task('a', -1), task('b', -3), task('c', 0)]))).toBe('Move 2 older tasks to tomorrow')
  })
})

describe('the day in a few sentences', () => {
  const lunch = event('Lunch with Sam', '13:00', '14:00')
  const dentist = event('Dentist', '15:20', '16:00')
  const choir = event('Choir', '19:00', '21:00')
  const run = event('School run', '08:30', '08:50')
  const dinner = { text: 'Mushroom risotto', rest: ' for dinner', to: '/?item=r', with: true }
  const trip = { text: 'Lisbon', rest: ' until Monday', to: '/trip' }
  const done = (...texts: string[]) => texts.map((text) => ({ text, to: '/tasks' }))

  it('says how long a busy day lasts, and leaves the names to the list', () => {
    expect(say('08:00', { events: [dentist, run, lunch] })).toEqual(['Busy until 16:00, then the rest of the day is yours.'])
    // One that ends late leaves no rest of the day.
    expect(say('10:00', { events: [choir, dentist, lunch] })).toEqual(['3 things on today.'])
  })

  it('counts a few, and says once some are over', () => {
    expect(say('08:00', { events: [lunch, dentist] })).toEqual(['2 things on today, and free from 16:00.'])
    expect(say('08:00', { events: [lunch] })).toEqual(['One thing on today.'])
    expect(say('14:30', { events: [lunch, dentist] })).toEqual(['One thing left on today.'])
    const late = event('Night train', '16:00', '23:00', { end: '2026-12-23T07:00:00' })
    expect(say('14:30', { events: [dentist, late] })).toEqual(['2 things on today.'])
  })

  it('calls a day with little to do clear', () => {
    expect(say('10:00')).toEqual(['A clear day.'])
    expect(say('10:00', { due: 3 })).toEqual(['A clear day.'])
    expect(say('10:00', { due: 4 })).toEqual(['Nothing in the calendar today.'])
    expect(say('16:30', { events: [lunch] })).toEqual(['The rest of the day is yours.'])
    expect(say('16:30', { events: [lunch], due: 4 })).toEqual(['Nothing else in the calendar today.'])
  })

  it('leaves all-day events out', () => {
    expect(say('10:00', { events: [holiday] })).toEqual(['A clear day.'])
    expect(say('10:00', { events: [holiday, dentist] })).toEqual(['One thing on today.'])
    // Nor does it say the calendar is empty, which it isn't.
    expect(say('10:00', { events: [holiday], due: 1 })).toEqual([])
  })

  it('doesn’t call the day empty when the calendar couldn’t be asked', () => {
    expect(say('10:00', { due: 2, calendar: false })).toEqual([])
    expect(say('19:00', { due: 2, calendar: false })).toEqual([])
  })

  it('says what’s for dinner, as part of a clear day', () => {
    expect(say('10:00', { events: [dentist], lines: [dinner] })).toEqual(['One thing on today.', 'Mushroom risotto for dinner.'])
    expect(say('10:00', { lines: [dinner] })).toEqual(['A clear day, with mushroom risotto for dinner.'])
    expect(say('17:30', { lines: [dinner] })).toEqual(['The evening is yours, with mushroom risotto for dinner.'])
    expect(say('19:30', { lines: [dinner] })).toEqual(['The evening is yours.'])
  })

  it.each(['Thai green curry', 'Beef Wellington', 'Nana’s stew', 'BBQ ribs'])('keeps the capital of %s', (text) => {
    expect(say('10:00', { lines: [{ ...dinner, text }] })).toEqual([`A clear day, with ${text} for dinner.`])
  })

  it('has no clear days on a trip', () => {
    expect(say('10:00', { lines: [trip] })).toEqual(['Nothing in the calendar today.', 'Lisbon until Monday.'])
  })

  it('looks back on what was done in the evening', () => {
    expect(say('19:00', { done: done('Stretch') })).toEqual(['Stretch done, and the evening is yours.'])
    expect(say('16:00', { done: done('Stretch') })).toEqual(['A clear day.'])
    expect(say('19:00', { done: done('Food shop', 'Ring the plumber', 'Stretch', 'Read'), due: 9 })).toEqual([
      'That was a good day.',
      'Food shop, Ring the plumber and 2 more done.',
    ])
  })

  it('says nothing about little or nothing being done', () => {
    expect(say('19:00', { due: 6 })).toEqual(['The evening is yours.'])
  })

  it('doesn’t give away an evening with something on', () => {
    const events = [lunch, choir]
    expect(say('18:00', { events, done: done('Stretch') })).toEqual(['Stretch done.', 'One thing left on today.'])
    expect(say('18:00', { events, done: done('a', 'b', 'c', 'd') })[0]).toBe('A good day so far.')
  })

  it('says good night', () => {
    expect(say('22:30')).toEqual(['Sleep well.'])
    expect(say('22:30', { done: done('Stretch') })).toEqual(['Stretch done.', 'Sleep well.'])
  })
})

describe('what was done', () => {
  const words = (...texts: string[]) => read([doneWords(texts.map((text) => ({ text, to: '/' })))])[0]

  it('names up to three, or two and how many more', () => {
    expect(words('A')).toBe('A done')
    expect(words('A', 'B')).toBe('A and B done')
    expect(words('A', 'B', 'C')).toBe('A, B and C done')
    expect(words('A', 'B', 'C', 'D')).toBe('A, B and 2 more done')
  })

  it('reads as words, and not at length', () => {
    expect(words('Call @Sam Reed.')).toBe('Call Sam Reed done')
    expect(words('Write to the council about the bins on the corner')).toBe('Write to the council about the bins on… done')
  })

  it('takes tasks and habits by turns after the food shop, without the steps of a task', () => {
    const tasks = [
      task('a', 0, { text: 'A' }),
      task('step', 0, { text: 'Step', parent_id: 'a' }),
      task('b', 0, { text: 'B', parent_id: 'open' }),
    ]
    const small = [{ text: 'Stretch', to: '/habits' }]
    expect(doneThings(tasks, true, small).map((d) => d.text)).toEqual(['Food shop', 'A', 'Stretch', 'B'])
  })
})

describe('the list of what is still to come', () => {
  const lunch = event('Lunch with Sam', '13:00', '14:00', { location: 'Corner Café, 1 High Street' })

  it('says when, and what helps beside it', () => {
    const says = (now: string, e = lunch) => [startOf(e, at(now)), besideEvent(e, at(now))]
    expect(says('10:00')).toEqual(['13:00', 'Corner Café'])
    expect(says('12:40')).toEqual(['13:00', 'in 20 minutes'])
    expect(says('12:59')).toEqual(['13:00', 'in 1 minute'])
    expect(says('13:00')).toEqual(['Now', 'until 14:00'])
    expect(says('10:00', { ...lunch, location: 'https://call.example.com/x' })).toEqual(['13:00', ''])
    expect(says('10:00', { ...lunch, location: null })).toEqual(['13:00', ''])
    expect(says('13:30', { ...lunch, end: '2026-12-23T07:00:00' })).toEqual(['Now', 'until tomorrow'])
  })

  it('finds what tomorrow starts with', () => {
    const on = (title: string, start: string) =>
      event(title, '09:00', '10:00', { start: `2026-12-${start}:00`, end: '2026-12-23T23:00:00' })
    const events = [holiday, on('Night train', '22T22:00'), on('Later', '23T11:00'), on('School run', '23T08:30')]
    expect(firstTomorrow(events, at('19:00'))?.title).toBe('School run')
    expect(firstTomorrow([holiday], at('19:00'))).toBeUndefined()
  })

  it('opens everything over the calendar, a booking from an email too', () => {
    expect(eventPage(event('reminder:t', '09:00', '10:00', { item_id: 'x', account_id: undefined }))).toBe('/calendar?event=reminder%3At')
    expect(eventPage(event('a b@c', '09:00', '10:00', { account_id: '' }))).toBe('/calendar?event=a+b%40c')
    expect(eventPage(event('x', '09:00', '10:00', { account_id: '42' }))).toBe('/calendar?event=x&account=42')
  })
})

describe('the horizon', () => {
  it('runs from six in the morning to ten at night', () => {
    expect([at('06:00'), at('14:00'), at('22:00')].map(along)).toEqual([0, 0.5, 1])
    expect([at('03:00'), at('23:30')].map(along)).toEqual([0, 1])
  })

  it('carries the events still to come, soonest first', () => {
    const events = [holiday, event('Late', '19:00', '20:00'), event('Over', '09:00', '10:00'), event('On', '11:30', '12:30')]
    expect(stillToCome(events, at('12:00')).map((e) => e.title)).toEqual(['On', 'Late'])
  })
})
