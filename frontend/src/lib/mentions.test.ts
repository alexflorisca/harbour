import { expect, it } from 'vitest'
import type { Contact, Mentionable } from '../api'
import { choices, leftOfPicked, mentionParts, nameAtEnd, rememberPicked, withoutPicked } from './mentions'

const words = (before: string, brackets?: boolean) => nameAtEnd(before, brackets)?.words
const person = (name: string, sent = 0, emails = [`${sent}@example.com`]) => ({ id: name, name, emails, sent, received: 0 }) as Contact
const note = (name: string) => ({ name, to: `/?item=${name}`, icon: '', kind: 'note', source: 'manual' }) as Mentionable
const offered = (typed: string, people: Contact[], found: Mentionable[] = [], things = false) =>
  choices({ words: typed, things }, people, found).map((c) => c.name)

it('starts at an @ of its own, not one in an address or beside a space', () => {
  expect(words('@')).toBe('')
  expect(words('add @sa')).toBe('sa')
  expect(words('line\n(@Sarah Jo')).toBe('Sarah Jo')
  expect(words('sam@example')).toBeUndefined()
  expect(words('lunch @ Nando')).toBeUndefined()
  expect(words('@sam\nnext line')).toBeUndefined()
  expect(words('x'.repeat(200) + '@sa')).toBeUndefined()
})

it('starts at [[ only where links can be made', () => {
  expect(nameAtEnd('see [[boat tr', true)).toEqual({ words: 'boat tr', length: 9, things: true })
  expect(words('see [[boat')).toBeUndefined()
  expect(words('see [[boat]] and', true)).toBeUndefined()
})

it('offers people first, whoever there is most email with at the top, then notes and files', () => {
  const people = [person('Lee Sams', 90), person('Sam Reed', 2), person('Sam Cole', 9), person('sam@example.com', 50)]
  expect(offered('sam', people, [note('Sam’s party'), note('Budget')])).toEqual(['Sam Cole', 'Sam Reed', 'Lee Sams', 'Sam’s party'])
  expect(offered('sam', people, [note('Sam’s party')], true)).toEqual(['Sam’s party'])
})

it('gets out of the way once the words are no longer a name', () => {
  const people = [person('Sam Reed'), person('Sam Reedman')]
  expect(offered('Sam Reed', people)).toEqual(['Sam Reed', 'Sam Reedman'])
  expect(offered('Sam Reed ', people)).toEqual([])
  expect(offered('sam to the policy', people)).toEqual([])
})

it('keeps a date in a picked name from being read as the task’s', () => {
  rememberPicked('Lunch 12 June')
  const { blank, back } = withoutPicked('Read @Lunch 12 June tomorrow')
  expect(blank).toHaveLength('Read @Lunch 12 June tomorrow'.length)
  expect(blank).not.toContain('June')
  expect(back(blank.replace(' tomorrow', ''))).toBe('Read @Lunch 12 June')
})

it('cuts a text at the names in it, with one @ whether or not it was typed', () => {
  const to = '/contacts?contact=1'
  expect(
    mentionParts('Add Sam and @Kim', [
      { start: 4, end: 7, to },
      { start: 12, end: 16, to },
    ]),
  ).toEqual(['Add ', { name: 'Sam', to }, ' and ', { name: 'Kim', to }])
})

it('finds what is left of a name when some of it is deleted', () => {
  rememberPicked('Sam Reed')
  const text = 'Meet @Sam Reed at 3'
  expect(leftOfPicked(text, 'Meet @Sam Ree at 3', 13)).toEqual([5, 13])
  expect(leftOfPicked(text, 'Meet @Sm Reed at 3', 7)).toEqual([5, 13])
  expect(leftOfPicked(text, 'Meet @Sam at 3', 9)).toEqual([5, 9])
  // Nothing of it is left, it wasn't touched, or it was changed by typing.
  expect(leftOfPicked(text, 'Meet  at 3', 5)).toBeNull()
  expect(leftOfPicked(text, 'Meet @Sam Reedat 3', 14)).toBeNull()
  expect(leftOfPicked(text, 'Met @Sam Reed at 3', 2)).toBeNull()
  expect(leftOfPicked(text, 'Meet @Sam Reeds at 3', 15)).toBeNull()
})
