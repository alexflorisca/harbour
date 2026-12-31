import { addDays, format } from 'date-fns'
import { describe, expect, it } from 'vitest'
import type { CalendarEvent, Reminder, Task } from '../../api'
import { inChosenOrder } from '../../components/MostImportant'
import { eventPage } from '../../lib/events'
import { along } from '../../lib/light'
import { daySentences, forToday, moveLabel, stillToCome, suggestedOrder, type Piece } from './day'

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
  read(daySentences({ now: at(now), events: [], calendar: true, due: 0, done: 0, lines: [], ...more }))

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

  it('names what is next and counts the rest, whatever order they come in', () => {
    expect(say('10:00', { events: [choir, dentist, lunch] })).toEqual(['Lunch with Sam at 13:00, and 2 more after that.'])
    expect(say('10:00', { events: [lunch] })).toEqual(['Lunch with Sam at 13:00.'])
  })

  it('counts down the last hour', () => {
    expect(say('12:01', { events: [lunch] })).toEqual(['Lunch with Sam in 59 minutes.'])
    expect(say('12:59', { events: [lunch] })).toEqual(['Lunch with Sam in 1 minute.'])
    expect(say('12:00', { events: [lunch] })).toEqual(['Lunch with Sam at 13:00.'])
  })

  it('says when what is on ends, then what follows', () => {
    expect(say('13:00', { events: [lunch, dentist] })).toEqual(['Lunch with Sam until 14:00.', 'Then Dentist at 15:20.'])
    const late = event('Night train', '22:00', '23:00', { end: '2026-12-23T07:00:00' })
    expect(say('22:30', { events: [late] })).toEqual(['Night train until tomorrow.'])
  })

  it('leaves out what has ended', () => {
    expect(say('16:00', { events: [lunch, dentist], due: 1 })).toEqual(['Nothing else in the calendar today.'])
  })

  it('leaves all-day events out', () => {
    expect(say('10:00', { events: [holiday] })).toEqual(['A clear day.'])
    expect(say('10:00', { events: [holiday, dentist] })).toEqual(['Dentist at 15:20.'])
    // Nor does it say the calendar is empty, which it isn't.
    expect(say('10:00', { events: [holiday], due: 1 })).toEqual([])
  })

  it('calls a day clear only with nothing in it at all', () => {
    expect(say('10:00')).toEqual(['A clear day.'])
    expect(say('18:00', { events: [lunch], done: 2 })).toEqual(['A clear evening.', '2 things done today.'])
    expect(say('18:00', { events: [lunch], shop: true })).toEqual(['A clear evening.', 'Food shop done.'])
    expect(say('10:00', { due: 2 })).toEqual(['Nothing in the calendar today.'])
  })

  it('doesn’t call the calendar empty when it couldn’t be asked', () => {
    expect(say('10:00', { due: 2, calendar: false })).toEqual([])
  })

  it('ends with what modules have to say', () => {
    const lines = [{ text: 'Mushroom risotto', rest: ' for dinner', to: '/?item=r' }]
    expect(say('10:00', { events: [dentist], lines })).toEqual(['Dentist at 15:20.', 'Mushroom risotto for dinner.'])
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
