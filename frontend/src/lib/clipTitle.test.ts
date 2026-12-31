import { expect, test } from 'vitest'
import { givenTitle } from './clipTitle'

test.each([
  ['How to descale a kettle', 'https://example.com/kettle', 'How to descale a kettle'],
  ['', 'https://example.com/kettle', null],
  ['https://example.com/kettle', 'https://example.com/kettle?utm=1', null],
  ['annual report.pdf', 'https://example.com/files/annual%20report.pdf?dl=1', null],
  ['example.com/files/a.pdf', 'https://example.com/files/a.pdf', null],
  ['example.com', 'https://example.com/', null],
  ['100% wool', 'https://example.com/100%', '100% wool'],
])('a shared title of %j for %s', (title, url, expected) => {
  expect(givenTitle(title, url)).toBe(expected)
})
