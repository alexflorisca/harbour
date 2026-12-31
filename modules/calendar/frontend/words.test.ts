import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { CalendarEvent } from '@/api'
import { answered, callName, notesText, placeLink, soon, whenOf, whenWords } from './words'

const now = new Date(2026, 11, 23, 9, 0)
const event = (start: string, end: string, all_day = false) => ({ id: 'e', title: 'E', start, end, all_day }) as CalendarEvent
const words = (...e: Parameters<typeof event>) => Object.values(whenWords(event(...e), now))

// The wording says "Today", so today is fixed.
beforeEach(() => vi.useFakeTimers({ now: new Date('2026-12-23T09:00:00') }))
afterEach(() => vi.useRealTimers())

it('says when an event is', () => {
  expect(words('2026-12-23T14:00:00', '2026-12-23T15:30:00')).toEqual(['14:00 – 15:30', 'Today, Wednesday 23 December · 1 h 30 min'])
  expect(words('2027-01-08T14:00:00', '2027-01-08T14:30:00')).toEqual(['14:00 – 14:30', 'Friday 8 January · 30 min'])
  expect(words('2027-07-09T14:00:00', '2027-07-09T14:30:00')[1]).toBe('Friday 9 July 2027 · 30 min')
  expect(words('2026-12-24T22:00:00', '2026-12-25T02:00:00')).toEqual(['Thu 24 Dec, 22:00 – Fri 25 Dec, 02:00', '4 h'])
  expect(words('2026-12-25T22:00:00', '2026-12-26T00:00:00')[0]).toBe('22:00 – 00:00')
  // Google ends an all-day event on the day after its last.
  expect(words('2026-12-25', '2026-12-26', true)).toEqual(['Friday 25 December', 'All day'])
  expect(words('2026-12-25', '2026-12-28', true)).toEqual(['Fri 25 December – Sun 27 December', '3 days'])
})

it('says how soon only for something on or still to come today', () => {
  expect(soon(event('2026-12-23T08:30:00', '2026-12-23T09:30:00'), now)).toBe('Now')
  expect(soon(event('2026-12-23T11:15:00', '2026-12-23T12:00:00'), now)).toBe('In 2 h 15 min')
  expect(soon(event('2026-12-23T08:00:00', '2026-12-23T09:00:00'), now)).toBeNull()
  expect(soon(event('2026-12-24T08:00:00', '2026-12-24T09:00:00'), now)).toBeNull()
})

it('gives the form an event’s own times', () => {
  expect(whenOf(event('2026-12-24T22:00:00', '2026-12-25T02:00:00'))).toEqual({ day: '2026-12-24', at: '22:00', minutes: 240 })
  expect(whenOf(event('2026-12-25', '2026-12-28', true))).toEqual({ day: '2026-12-25', at: null, last: '2026-12-27' })
})

it('only offers to join a web address', () => {
  expect(callName('https://us02web.zoom.us/j/1')).toBe('Zoom')
  expect(callName('https://calls.example/1')).toBe('the call')
  expect(callName('javascript:alert(1)')).toBeNull()
  expect(callName('https://zoom.us.example/1')).toBe('the call')
})

it('opens a place on the map, or the page it is', () => {
  expect(placeLink('14 Quay Street\nBristol')).toBe('https://www.google.com/maps/search/?api=1&query=14+Quay+Street%2C+Bristol')
  expect(placeLink('https://example.com/room')).toBe('https://example.com/room')
})

it('keeps a link’s address when notes are edited as plain text', () => {
  expect(
    notesText([
      { text: 'See ' },
      { text: 'the plan', href: 'https://a.example' },
      { text: 'https://b.example', href: 'https://b.example' },
    ]),
  ).toBe('See the plan (https://a.example)https://b.example')
})

it('groups people by their answer, in the order that matters', () => {
  const people = [
    { name: 'A', email: 'a', answer: null },
    { name: 'B', email: 'b', answer: 'yes' as const },
    { name: 'C', email: 'c', answer: 'yes' as const },
  ]
  expect(answered(people)).toEqual([
    { label: 'Going', people: [people[1], people[2]] },
    { label: 'No answer yet', people: [people[0]] },
  ])
})
