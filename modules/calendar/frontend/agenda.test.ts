import { describe, expect, it } from 'vitest'
import type { CalendarEvent } from '@/api'
import { agenda, type DayBlock, farOff, fold, openDays, overlapping, type OpenBlock, place } from './agenda'
import type { Day } from './api'

const NOW = new Date(2026, 11, 14, 11, 0)

const event = (title: string, start: string, end: string, more: Partial<CalendarEvent> = {}): CalendarEvent => ({
  id: title,
  title,
  all_day: !start.includes('T'),
  start,
  end,
  location: null,
  link: null,
  ...more,
})
const on = (n: number, from: string, to: string, title: string) => event(title, `2026-12-${n}T${from}:00`, `2026-12-${n}T${to}:00`)

/** `count` days from Monday 14 December, each with the events on it, as the server sends them. */
const days = (count: number, events: CalendarEvent[] = [], extra: Record<string, Partial<Day>> = {}): Day[] =>
  Array.from({ length: count }, (_, n) => {
    const day = `2026-12-${14 + n}`
    return {
      day,
      events: events.filter((e) => (e.all_day ? e.start <= day && day < e.end : e.start.slice(0, 10) <= day && day <= e.end.slice(0, 10))),
      tasks: [],
      reminders: [],
      clear: [],
      ...extra[day],
    }
  })

const outline = (d: Day[]) => agenda(d, NOW).map((b) => (b.kind === 'open' ? `${b.days} open` : b.day.day.slice(-2)))
const flow = (b: DayBlock) => b.flow.map((m) => (m.kind === 'event' ? m.event.title : m.kind === 'free' ? m.label : 'now'))

describe('agenda', () => {
  it('lists days with something on them and closes up the open ones between', () => {
    const d = days(9, [on(18, '09:00', '10:00', 'Dentist')], {
      '2026-12-15': { tasks: [{ id: 't', text: 'Post the card' }] },
      '2026-12-20': { clear: ['evening'] },
    })
    // Today is always there; the open days after the last thing are left for whatever loads next.
    expect(outline(d)).toEqual(['14', '15', '2 open', '18', '1 open', '20'])
  })

  it('lists an event over several days once, and names it on the days it covers', () => {
    const d = days(8, [event('Lisbon', '2026-12-15', '2026-12-18'), on(16, '12:00', '13:00', 'Lunch'), on(20, '12:00', '13:00', 'Match')])
    const got = agenda(d, NOW)
    expect(outline(d)).toEqual(['14', '15', '16', '1 open', '2 open', '20'])
    expect((got[1] as DayBlock).allDay.map((e) => e.title)).toEqual(['Lisbon'])
    expect(got[2]).toMatchObject({ allDay: [], during: ['Lisbon'] })
    expect(got.slice(3, 5).map((b) => b.during)).toEqual([['Lisbon'], []])
  })

  it('shows a trip already under way on today', () => {
    const [today] = agenda(days(2, [event('Lisbon', '2026-12-12', '2026-12-16')]), NOW) as DayBlock[]
    expect(today.allDay.map((e) => e.title)).toEqual(['Lisbon'])
  })

  it('keeps an event that runs past midnight on the day it starts', () => {
    const d = days(3, [event('Night flight', '2026-12-15T22:00:00', '2026-12-16T06:00:00')])
    expect(outline(d)).toEqual(['14', '15'])
  })

  it('starts today from now, with what is over kept apart', () => {
    const [today] = agenda(days(1, [on(14, '09:00', '10:00', 'Stand-up'), on(14, '14:00', '15:00', 'Review')]), NOW) as DayBlock[]
    expect(today.earlier.map((m) => m.event.title)).toEqual(['Stand-up'])
    expect(flow(today)).toEqual(['now', 'Free until 14:00', 'Review', 'Free from 15:00'])
  })

  it('leaves today empty once its events are over', () => {
    const [today] = agenda(days(1, [on(14, '09:00', '10:00', 'Stand-up')]), NOW) as DayBlock[]
    expect(today.earlier).toHaveLength(1)
    expect(today.flow).toEqual([])
  })

  it('names only gaps of an hour or more between events on other days', () => {
    const d = days(2, [on(15, '10:00', '11:00', 'A'), on(15, '11:45', '12:00', 'B'), on(15, '13:00', '14:00', 'C')])
    expect(flow(agenda(d, NOW)[1] as DayBlock)).toEqual(['A', 'B', '1 h free', 'C'])
  })
})

describe('fold', () => {
  const full = (n: number) => Array.from({ length: 7 }, (_, i) => on(n, `${10 + i}:00`, `${10 + i}:30`, `E${i}`))
  const folded = (n: number, events = full(n)) => {
    const b = agenda(days(4, events), NOW).find((x) => x.kind === 'day' && x.day.day.endsWith(String(n))) as DayBlock
    return fold(b.flow, b.day.day, NOW)
  }

  it('folds a very full day further off, but never today or tomorrow', () => {
    expect(folded(16)).toMatchObject({ more: 3, until: '16:30' })
    expect(folded(16).shown).toHaveLength(4)
    expect(folded(15).more).toBe(0)
    expect(folded(14).more).toBe(0)
    expect(folded(16, full(16).slice(1)).more).toBe(0)
  })
})

describe('overlapping', () => {
  it('marks events that begin before an earlier one ends, even with a short one between', () => {
    const d = days(2, [
      on(15, '10:00', '13:00', 'Long'),
      on(15, '10:30', '11:00', 'Short'),
      on(15, '12:00', '12:30', 'Late'),
      on(15, '13:00', '14:00', 'After'),
    ])
    expect([...overlapping((agenda(d, NOW)[1] as DayBlock).flow)]).toEqual(['Short', 'Late'])
  })
})

describe('words', () => {
  const open = (from: string, to: string, n: number): OpenBlock => ({ kind: 'open', from, to, days: n, during: [] })

  it('names open days by weekday when near and by date further off', () => {
    expect(openDays(open('2026-12-15', '2026-12-15', 1), NOW)).toBe('Tomorrow')
    expect(openDays(open('2026-12-15', '2026-12-17', 3), NOW)).toBe('Tomorrow to Thursday')
    expect(openDays(open('2026-12-19', '2026-12-20', 2), NOW)).toBe('Saturday and Sunday')
    expect(openDays(open('2026-12-19', '2026-12-21', 3), NOW)).toBe('19 to 21 December')
    expect(openDays(open('2026-12-29', '2027-01-04', 7), NOW)).toBe('29 December to 4 January')
    expect(openDays(open('2026-12-29', '2026-12-29', 1), NOW)).toBe('Tuesday 29 December')
  })

  it('says how far off a day is only once it is two weeks away', () => {
    expect(['2026-12-27', '2026-12-28', '2027-03-20'].map((d) => farOff(d, NOW))).toEqual(['', 'in 2 weeks', 'in 3 months'])
  })

  it('reads a link to a call as a video call', () => {
    const at = (more: Partial<CalendarEvent>) => place(event('x', '2026-12-15', '2026-12-16', more))
    expect(at({ location: 'https://zoom.us/j/1' })).toBe('Video call')
    expect(at({ call_url: 'https://meet.google.com/x' })).toBe('Video call')
    expect(at({ location: 'Room 4', call_url: 'https://meet.google.com/x' })).toBe('Room 4')
    expect(at({})).toBe('')
  })
})
