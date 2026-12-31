// @vitest-environment happy-dom
import { afterEach, expect, it, vi } from 'vitest'
import { copyText } from './copy'
import { newId } from './newId'

afterEach(() => vi.unstubAllGlobals())

it('makes ids and copies on a page opened over plain http, where browsers leave parts out', async () => {
  vi.stubGlobal('crypto', { getRandomValues: crypto.getRandomValues.bind(crypto) })
  expect(newId()).toMatch(/^[0-9a-f]{32}$/)
  expect(newId()).not.toBe(newId())

  vi.stubGlobal('navigator', {})
  let copied = ''
  document.execCommand = vi.fn(() => {
    copied = document.querySelector('textarea')!.value
    return true
  })
  expect(await copyText('One\ntwo')).toBe(true)
  expect(copied).toBe('One\ntwo')
  expect(document.querySelector('textarea')).toBeNull()
})
