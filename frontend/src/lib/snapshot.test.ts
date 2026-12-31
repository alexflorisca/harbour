import extensionCopy from '../../../extension/chrome/snapshot.js?raw'
import { describe, expect, it } from 'vitest'
import { bookmarklet } from '../pages/Clip'
import ownCopy from './snapshot.js?raw'

describe('page snapshot', () => {
  it('the Chrome extension has the same copy as the bookmarklet', () => {
    expect(extensionCopy).toBe(ownCopy)
  })

  it('the bookmarklet is one address that runs the snapshot', () => {
    const link = bookmarklet('https://harbour.example')
    expect(link.startsWith('javascript:')).toBe(true)
    expect(link).not.toMatch(/\s/)
    const code = decodeURIComponent(link.slice('javascript:'.length))
    expect(code).toContain('function harbourSnapshot()')
    expect(code).toContain('html=harbourSnapshot()')
    expect(() => new Function(code)).not.toThrow()
  })
})
