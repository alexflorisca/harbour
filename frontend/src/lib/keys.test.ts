import { afterEach, describe, expect, it, vi } from 'vitest'

const load = async (platform: string) => {
  vi.resetModules()
  vi.stubGlobal('navigator', { platform })
  return import('./keys')
}

afterEach(() => vi.unstubAllGlobals())

describe('keys', () => {
  it('keeps the Mac symbols on a Mac', async () => {
    const { keys } = await load('MacIntel')
    expect(keys('⌥T adds from anywhere')).toBe('⌥T adds from anywhere')
  })
  it('names Ctrl and Alt on other keyboards', async () => {
    const { keys } = await load('Win32')
    expect(keys('⌘K')).toBe('Ctrl+K')
    expect(keys('⌥T adds from anywhere')).toBe('Alt+T adds from anywhere')
    expect(keys('⇧⌘G')).toBe('Ctrl+Shift+G')
    expect(keys('⌘⌫')).toBe('Ctrl+Backspace')
    expect(keys('⌥⌘P')).toBe('Ctrl+Alt+P')
  })
})
