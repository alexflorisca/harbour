// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { addOverKinds, closeOver, openOver, overAt, readOver, writeOver } from './over'

addOverKinds(['event', 'mail'])

const at = (address: string, over = 0, idx = 1) => window.history.replaceState({ idx, usr: over ? { over } : null }, '', address)
const navigate = vi.fn()
const went = () => navigate.mock.calls[0]

beforeEach(() => navigate.mockReset())

describe('what is open over a page', () => {
  it('is read from the address in the order it was opened, two of a kind included', () => {
    const { own, stack } = readOver('?list=home&contact=a&event=e&account=work&contact=b')
    expect(own.toString()).toBe('list=home')
    expect(stack).toEqual([
      { kind: 'contact', id: 'a' },
      { kind: 'event', id: 'e', account: 'work' },
      { kind: 'contact', id: 'b' },
    ])
    expect(writeOver(own, stack)).toBe('?list=home&contact=a&event=e&account=work&contact=b')
  })

  it('leaves alone what belongs to the page', () => {
    expect(readOver('?item=1&account=x').stack).toEqual([])
    expect(readOver('?item=1&account=x').own.toString()).toBe('item=1&account=x')
  })
})

describe('opening', () => {
  it('puts it on top and leaves the page as it is', () => {
    at('/tasks?list=home&task=t', 1)
    openOver(navigate, { kind: 'mail', id: 'm' })
    expect(went()).toEqual([{ pathname: '/tasks', search: '?list=home&task=t&mail=m' }, { state: { over: 2 } }])
  })

  it('goes back to what is open already', () => {
    at('/home?task=t&note=n&contact=c', 3)
    openOver(navigate, { kind: 'task', id: 't' })
    expect(went()).toEqual([-2])
    window.dispatchEvent(new PopStateEvent('popstate'))
  })

  it('goes back to the note the page is of', () => {
    at('/?item=n&event=e', 1)
    openOver(navigate, { kind: 'note', id: 'n' })
    expect(went()).toEqual([-1])
    window.dispatchEvent(new PopStateEvent('popstate'))
  })

  it('does nothing for what is on top', () => {
    at('/home?task=t', 1)
    openOver(navigate, { kind: 'task', id: 't' })
    expect(navigate).not.toHaveBeenCalled()
  })
})

describe('closing', () => {
  it('goes back once, however often it is asked', () => {
    at('/home?task=t&note=n', 2)
    closeOver(navigate, { kind: 'note', id: 'n' })
    closeOver(navigate, { kind: 'note', id: 'n' })
    expect(navigate.mock.calls).toEqual([[-1]])
    window.dispatchEvent(new PopStateEvent('popstate'))
  })

  it('only takes it out of an address that was come to from outside', () => {
    at('/calendar?event=e&account=work&contact=c')
    closeOver(navigate, { kind: 'contact', id: 'c' })
    expect(went()).toEqual([{ pathname: '/calendar', search: '?event=e&account=work' }, { replace: true }])
  })

  it('takes what was opened from it along', () => {
    at('/home?task=t&note=n')
    closeOver(navigate, { kind: 'task', id: 't' })
    expect(went()).toEqual([{ pathname: '/home', search: '' }, { replace: true }])
  })
})

describe('links', () => {
  it('lead to what they are of', () => {
    expect(overAt('/?item=n')).toEqual({ kind: 'note', id: 'n' })
    expect(overAt('/tasks?task=t')).toEqual({ kind: 'task', id: 't' })
    expect(overAt('/contacts?contact=mail%3Aa')).toEqual({ kind: 'contact', id: 'mail:a' })
    expect(overAt('/about/p')).toEqual({ kind: 'about', id: 'p' })
    for (const other of ['/', '/tasks', '/?notebook=x', 'https://elsewhere.example/?item=n', 'mailto:a@b.example'])
      expect(overAt(other)).toBeNull()
  })
})
