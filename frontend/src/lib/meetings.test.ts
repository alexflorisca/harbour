import { describe, expect, it } from 'vitest'
import type { CalendarEvent } from '../api'
import { aboutToStart, due, offerNow } from './meetings'

const at = Date.parse('2026-12-21T10:00:00Z')
const meeting: CalendarEvent = {
  id: 'a',
  title: 'Weekly plan',
  all_day: false,
  start: '2026-12-21T10:00:00Z',
  end: '2026-12-21T10:30:00Z',
  location: null,
  link: null,
  meeting: true,
}
const min = 60_000

describe('offerNow', () => {
  it('offers a meeting from just before it starts until a while into it', () => {
    expect(offerNow(meeting, at - 2 * min)).toBe(false)
    expect(offerNow(meeting, at - min)).toBe(true)
    expect(offerNow(meeting, at + 15 * min)).toBe(true)
    expect(offerNow(meeting, at + 25 * min)).toBe(false)
  })
  it('starts recording at once only near the meeting, and before that plans it', () => {
    expect(aboutToStart(meeting, at - 24 * 60 * min)).toBe(false)
    expect(aboutToStart(meeting, at - 10 * min)).toBe(false)
    expect(aboutToStart(meeting, at - 4 * min)).toBe(true)
    expect(aboutToStart(meeting, at + 5 * min)).toBe(true)
  })
  it('records a planned meeting while it is on, unless that has been done', () => {
    const planned = { ...meeting, planned: true, recorded: false }
    expect(due(planned, at)).toBe(true)
    expect(due(planned, at + 15 * min)).toBe(true)
    expect(due(planned, at - 5 * min)).toBe(false)
    expect(due(planned, Date.parse(planned.end))).toBe(false)
    expect(due({ ...planned, planned: false }, at)).toBe(false)
    expect(due({ ...planned, recorded: true }, at)).toBe(false)
  })
  it('stops at the end of a short meeting, and never offers other events', () => {
    expect(offerNow({ ...meeting, end: '2026-12-21T10:10:00Z' }, at + 12 * min)).toBe(false)
    expect(offerNow({ ...meeting, meeting: false }, at)).toBe(false)
    expect(offerNow({ ...meeting, all_day: true }, at)).toBe(false)
  })
})
