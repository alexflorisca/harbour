import { expect, test } from 'vitest'
import { answerParts } from './answerParts'

const ana = { said: 'Ana Reyes-Holt', emails: ['ana.reyes-holt@example.com'] }
const short = { said: 'Ana Reyes', emails: ['ana@example.org'] }
const known = (n: number) => n <= 3
const parts = (text: string, people = [ana]) => answerParts(text, known, people)

test('a mark stays with the word before it and the full stop after', () => {
  expect(parts('She took over in May [1].')).toEqual([
    { kind: 'text', text: 'She took over in ' },
    { kind: 'marks', before: { kind: 'text', text: 'May' }, ns: [1], after: '.' },
  ])
  expect(parts('Both say so [1][2] and more')).toEqual([
    { kind: 'text', text: 'Both say ' },
    { kind: 'marks', before: { kind: 'text', text: 'so' }, ns: [1, 2], after: '' },
    { kind: 'text', text: ' and more' },
  ])
})

test('a long word or address leaves the mark to wrap', () => {
  expect(parts('ana.reyes-holt@example.com [1]')).toEqual([
    { kind: 'person', text: 'ana.reyes-holt@example.com', person: ana },
    { kind: 'marks', before: null, ns: [1], after: '' },
  ])
})

test('a number that is no source stays as written', () => {
  expect(parts('See clause [14].')).toEqual([{ kind: 'text', text: 'See clause [14].' }])
})

test('people are found by name and address, the longest name first', () => {
  expect(parts('Ana Reyes-Holt, not Ana Reyes', [short, ana])).toEqual([
    { kind: 'person', text: 'Ana Reyes-Holt', person: ana },
    { kind: 'text', text: ', not ' },
    { kind: 'person', text: 'Ana Reyes', person: short },
  ])
  expect(parts('Write to Help@example.net.')).toEqual([
    { kind: 'text', text: 'Write to ' },
    { kind: 'address', text: 'Help@example.net' },
    { kind: 'text', text: '.' },
  ])
})

test('a name inside a longer word is left alone', () => {
  expect(parts('Mariana Reyesson', [short])).toEqual([{ kind: 'text', text: 'Mariana Reyesson' }])
})
