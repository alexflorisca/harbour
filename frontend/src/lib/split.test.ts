// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest'
import { isList } from './split'

describe('isList', () => {
  it('treats notebooks, tags, searches and All items as lists', () => {
    for (const url of ['/', '/?notebook=abc', '/?tag=bills', '/?q=boiler', '/?view=notes']) expect(isList(url)).toBe(true)
  })
  it('lets notes and pages open beside', () => {
    for (const url of ['/?item=abc', '/?notebook=abc&item=abc', '/tasks', '/email', '/home']) expect(isList(url)).toBe(false)
  })
})
