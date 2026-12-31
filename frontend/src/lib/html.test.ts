import { describe, expect, it } from 'vitest'
import { webHref } from './html'

describe('webHref', () => {
  it('keeps web links and drops anything that could run code', () => {
    expect(webHref('https://example.com/pie')).toBe('https://example.com/pie')
    expect(webHref(' javascript:alert(1)')).toBe('')
    expect(webHref('data:text/html,hi')).toBe('')
    expect(webHref(null)).toBe('')
  })
})
