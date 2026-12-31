import { expect, it } from 'vitest'
import type { Contact } from '../../api'
import { birthdays } from './birthdays'

const person = (given: string, more: Partial<Contact> = {}): Contact => ({
  id: given,
  name: `${given} Example`,
  given,
  family: 'Example',
  emails: [`${given.toLowerCase()}@example.com`],
  sent: 1,
  received: 1,
  last_at: null,
  page_id: null,
  ...more,
})

it('mentions birthdays up to six days off, over the new year too', () => {
  const people = [
    person('Gone', { birthday: '1980-12-28' }),
    person('Later', { birthday: '01-05' }),
    person('Ola', { birthday: '1991-01-02' }),
    person('Sam', { birthday: '12-30' }),
    person('Kim'),
  ]
  const said = (now: string) => birthdays(people, new Date(now)).map((b) => `${b.person.given} ${b.when}`)
  expect(said('2026-12-29T23:30:00')).toEqual(['Sam tomorrow', 'Ola on Saturday'])
  expect(said('2026-12-30T00:10:00')).toEqual(['Sam today', 'Ola on Saturday'])
  expect(said('2026-12-20T12:00:00')).toEqual([])
})

it('keeps a 29 February birthday in every year', () => {
  const said = (now: string) => birthdays([person('Lee', { birthday: '1992-02-29' })], new Date(now)).map((b) => b.when)
  expect(said('2027-02-28T09:00:00')).toEqual(['today'])
  expect(said('2028-02-28T09:00:00')).toEqual(['tomorrow'])
})
