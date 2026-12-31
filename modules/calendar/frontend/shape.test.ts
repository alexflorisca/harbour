import { describe, expect, it } from 'vitest'
import type { CalendarEvent } from '@/api'
import type { Day } from './api'
import { duration, freeStarts, hourRange, level, moments, place, ridge, weekLine } from './shape'

const event = (title: string, start: string, end: string, all_day = false): CalendarEvent => ({
  id: title, title, all_day, start, end, location: null, link: null,
})
const day = (date: string, events: CalendarEvent[] = [], extra: Partial<Day> = {}): Day => ({
  day: date, events, tasks: [], reminders: [], clear: [], ...extra,
})

describe('level', () => {
  it('grows with time in events and the number of tasks', () => {
    expect(level(day('2026-12-14'))).toBe(0)
    expect(level(day('2026-12-14', [], { tasks: [{ id: 't', text: 'x' }] }))).toBe(1)
    expect(level(day('2026-12-14', [event('Work', '2026-12-14T09:00:00', '2026-12-14T17:00:00')]))).toBe(3)
  })
})

describe('weekLine', () => {
  it('says what today holds and where the week is fullest', () => {
    const week = [
      day('2026-12-14', [event('Dentist', '2026-12-14T09:30:00', '2026-12-14T10:00:00')]),
      day('2026-12-15'),
      day('2026-12-16', [event('Workshop', '2026-12-16T09:00:00', '2026-12-16T16:00:00')]),
      day('2026-12-17'),
    ]
    expect(weekLine(week)).toBe('One thing today. Fullest on Wednesday, with 2 open days.')
    expect(weekLine([day('2026-12-14'), day('2026-12-15')])).toBe('Nothing planned today. The rest of the week is open.')
    expect(weekLine([day('2026-12-14', [], { clear: ['day'] })])).toBe('Today is kept clear. The rest of the week is open.')
  })
})

describe('ridge', () => {
  // The heights the outline passes through at the middle of each day, 100 being the ground.
  const heights = (path: string) => [Number(/V([\d.]+)H50/.exec(path)![1]), ...[...path.matchAll(/([\d.]+)(?=[CH])/g)].slice(2).map((m) => Number(m[1]))]

  it('stands higher the fuller the day, flat when open, and no higher than full', () => {
    const [open, some, full, more] = heights(ridge([0, 60, 420, 900], 0))
    expect(open).toBe(100)
    expect(some).toBeLessThan(open)
    expect(full).toBeLessThan(some)
    expect(more).toBe(full)
  })
})

describe('moments', () => {
  it('names the free time around events', () => {
    const d = day('2026-12-14', [
      event('Dentist', '2026-12-14T09:30:00', '2026-12-14T10:00:00'),
      event('Lunch', '2026-12-14T12:30:00', '2026-12-14T13:30:00'),
    ])
    const got = moments(d, new Date('2026-12-01T12:00:00'))
    expect(got.map((m) => (m.kind === 'free' ? m.label : m.kind === 'event' ? m.event.title : 'now'))).toEqual([
      'Free until 09:30', 'Dentist', '2 h 30 min free', 'Lunch', 'Free from 13:30',
    ])
  })

  it('on today, starts from now and marks what has passed', () => {
    const d = day('2026-12-14', [
      event('Dentist', '2026-12-14T09:30:00', '2026-12-14T10:00:00'),
      event('Lunch', '2026-12-14T12:30:00', '2026-12-14T13:30:00'),
    ])
    const got = moments(d, new Date('2026-12-14T11:00:00'))
    expect(got[0]).toMatchObject({ kind: 'event', past: true })
    expect(got[1]).toEqual({ kind: 'now' })
    expect(got[2]).toMatchObject({ kind: 'free', label: '1 h 30 min free' })
    // The seconds of this minute don't take one off.
    expect(moments(d, new Date('2026-12-14T11:00:40'))[2]).toMatchObject({ label: '1 h 30 min free' })
  })

  it('marks an event under way as now, with no separate line', () => {
    const d = day('2026-12-14', [event('Lunch', '2026-12-14T12:30:00', '2026-12-14T13:30:00')])
    const got = moments(d, new Date('2026-12-14T13:00:00'))
    expect(got).toMatchObject([
      { kind: 'event', event: d.events[0], past: false, current: true },
      { kind: 'free', minutes: 510, label: 'Free from 13:30' },
    ])
  })

  it('says a day with nothing timed is free', () => {
    expect(moments(day('2026-12-15'), new Date('2026-12-14T11:00:00'))).toMatchObject([
      { kind: 'free', minutes: 840, label: 'Free all day' },
    ])
  })
})

describe('duration', () => {
  it('reads plainly', () => {
    expect([duration(45), duration(60), duration(150)]).toEqual(['45 min', '1 h', '2 h 30 min'])
  })
})

describe('place', () => {
  it('puts overlapping events side by side and the rest full width', () => {
    const d = day('2026-12-14', [
      event('A', '2026-12-14T09:00:00', '2026-12-14T10:00:00'),
      event('B', '2026-12-14T09:30:00', '2026-12-14T11:00:00'),
      event('C', '2026-12-14T10:00:00', '2026-12-14T10:30:00'),
      event('D', '2026-12-14T12:00:00', '2026-12-14T13:00:00'),
    ])
    const got = Object.fromEntries(place(d).map((p) => [p.event.title, [p.from, p.lane, p.lanes]]))
    expect(got).toEqual({ A: [540, 0, 2], B: [570, 1, 2], C: [600, 0, 2], D: [720, 0, 1] })
  })

  it('stretches the hours shown to fit early and late events', () => {
    expect(hourRange([day('2026-12-14')])).toEqual([7, 22])
    expect(hourRange([day('2026-12-14', [event('Flight', '2026-12-14T05:40:00', '2026-12-14T08:00:00')]),
      day('2026-12-15', [event('Gig', '2026-12-15T21:00:00', '2026-12-15T23:15:00')])])).toEqual([5, 24])
  })
})

describe('freeStarts', () => {
  it('offers the starts of free stretches, rounded up to the quarter hour', () => {
    const d = day('2026-12-14', [
      event('Standup', '2026-12-14T09:00:00', '2026-12-14T09:20:00'),
      event('Lunch', '2026-12-14T12:00:00', '2026-12-14T13:00:00'),
    ])
    expect(freeStarts(d, new Date('2026-12-13T10:00:00'))).toEqual(['08:00', '09:30', '13:00'])
  })

  it('skips stretches too short once rounded', () => {
    const d = day('2026-12-14', [
      event('A', '2026-12-14T08:00:00', '2026-12-14T09:05:00'),
      event('B', '2026-12-14T09:40:00', '2026-12-14T22:00:00'),
    ])
    expect(freeStarts(d, new Date('2026-12-13T10:00:00'))).toEqual([])
  })
})
