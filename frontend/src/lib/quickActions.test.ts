import { expect, test } from 'vitest'
import { addressIn, questionIn, type QuickAction } from './quickActions'

test.each<[QuickAction, string | null]>([
  ['open./tasks?task=abc', '/tasks?task=abc'],
  ['open./calendar?event=a+b&account=work', '/calendar?event=a+b&account=work'],
  ['open./?item=abc', '/?item=abc'],
  ['open./clip?url=https://elsewhere.example', null],
  ['open.//elsewhere.example/?item=abc', null],
  ['open.https://elsewhere.example', null],
  ['open./mail?compose=0123456789abcdef0123456789abcdef', '/mail?compose=0123456789abcdef0123456789abcdef'],
  ['open./mail?compose=new&to=someone', null],
  ['open./trips/0123456789abcdef0123456789abcdef', '/trips/0123456789abcdef0123456789abcdef'],
  ['go.tasks', null],
])('%s opens %s', (action, to) => expect(addressIn(action)).toBe(to))

test('a question typed on the home screen is told from other taps', () => {
  expect(questionIn('ask.When is the dentist?')).toBe('When is the dentist?')
  expect(questionIn('ask. ')).toBeNull()
  expect(questionIn('go.ask')).toBeNull()
})
