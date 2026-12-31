import { describe, expect, it } from 'vitest'
import { motionFor } from './pageMotion'

const at = (url: string) => {
  const u = new URL(url, 'http://x')
  return { pathname: u.pathname, search: u.search }
}
const move = (from: string, to: string, phone = false) => motionFor(at(from), at(to), phone)

describe('moving between pages', () => {
  it('opens out of Home, closes back into it, and moves across between other pages', () => {
    expect(move('/home', '/email')).toBe('open')
    expect(move('/home', '/?view=notes')).toBe('open')
    expect(move('/email', '/home')).toBe('close')
    expect(move('/tasks', '/calendar')).toBe('across')
  })

  it('stays still while a page only changes what it shows', () => {
    expect(move('/settings?tab=data', '/settings?tab=import')).toBeNull()
    expect(move('/?q=a', '/?q=ab')).toBeNull()
  })

  it('treats a note as a page of its own only on a phone', () => {
    expect(move('/', '/?item=a')).toBeNull()
    expect(move('/', '/?item=a', true)).toBe('across')
    expect(move('/?item=a', '/', true)).toBe('across')
    expect(move('/?item=a', '/?item=b', true)).toBeNull()
  })
})
