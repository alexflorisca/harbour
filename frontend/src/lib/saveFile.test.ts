// @vitest-environment happy-dom
import { expect, test } from 'vitest'
import { savedFrom } from './saveFile'

test.each([
  ['/api/files/0af3/content', { url: '/api/files/0af3/content', pdf: false }],
  ['/api/files/0af3/pages/2?width=1200', { url: '/api/files/0af3/content', pdf: true }],
  ['https://elsewhere.example/api/files/0af3/content', null],
  // A path that would be read as another site's address.
  [`${window.location.origin}//elsewhere.example/api/files/0af3/content`, null],
  ['/icons/logo.png', null],
  ['data:image/png;base64,AAAA', null],
])('what is saved from %s', (src, expected) => {
  expect(savedFrom(src)).toEqual(expected)
})
