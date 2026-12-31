import { describe, expect, it } from 'vitest'
import type { Contact } from '../../api'
import { boats, emailed, lately } from './near'

const now = new Date('2026-12-22T15:00:00')
const person = (given: string, last_at: string | null, more: Partial<Contact> = {}): Contact => ({
  id: `${given}${last_at}`,
  name: given,
  given,
  family: '',
  emails: [],
  sent: 1,
  received: 1,
  last_at,
  page_id: null,
  ...more,
})

describe('lately', () => {
  it('has the latest first, and leaves out people not heard from in two months', () => {
    const people = [
      person('Old', '2026-09-01T10:00:00'),
      person('Mum', '2026-12-21T10:00:00'),
      person('Never', null),
      person('Sam', '2026-12-22T10:00:00'),
    ]
    expect(lately(people, now).map((p) => p.name)).toEqual(['Sam', 'Mum'])
  })
})

describe('boats', () => {
  it('are for people who write back and have a first name', () => {
    const near = [person('Shop', now.toISOString(), { sent: 0 }), person('', now.toISOString()), person('Sam', now.toISOString())]
    expect(boats(near).map((b) => b.name)).toEqual(['Sam'])
  })

  it('tell two people with one first name apart', () => {
    const near = [
      person('Sam', '2026-12-22T10:00:00', { family: 'Okafor' }),
      person('Sam', '2026-12-21T10:00:00', { family: 'Lee' }),
      person('Mum', '2026-12-20T10:00:00'),
    ]
    expect(boats(near).map((b) => b.name)).toEqual(['Sam O', 'Sam L', 'Mum'])
  })
})

it.each([
  ['2026-12-22T00:10:00', 'Emailed today'],
  ['2026-12-21T23:50:00', 'Emailed yesterday'],
  ['2026-12-18T10:00:00', 'Emailed on Friday'],
  ['2026-12-10T10:00:00', 'Emailed last week'],
  ['2026-12-01T10:00:00', 'Emailed 3 weeks ago'],
])('says when: %s', (at, said) => expect(emailed(at, now)).toBe(said))
