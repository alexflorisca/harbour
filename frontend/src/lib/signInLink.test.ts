// @vitest-environment happy-dom
import { beforeEach, expect, test } from 'vitest'
import { codeIn, codeInSearch } from './signInLink'

beforeEach(() => sessionStorage.clear())

test('a code is taken only from Harbour’s own link, and only once', () => {
  expect(codeIn('harbour://signed-in?code=ABCD-2345')).toBe('ABCD-2345')
  expect(codeIn('harbour://signed-in?code=ABCD-2345')).toBeNull()
  expect(codeIn('harbour://other?code=ABCD-2346')).toBeNull()
  expect(codeIn('https://example.com/?code=ABCD-2346')).toBeNull()
})

test('the computer apps find the code in the search their link opens', () => {
  expect(codeInSearch('?q=sign-in%3AABCD-2345')).toBe('ABCD-2345')
  expect(codeInSearch('?q=sign-in:ABCD-2345')).toBe('ABCD-2345')
  expect(codeInSearch('?q=how+to+sign-in')).toBeNull()
  expect(codeInSearch('')).toBeNull()
})
