import { describe, expect, it } from 'vitest'
import { firstEmoji } from './emoji'

describe('firstEmoji', () => {
  it('keeps a whole emoji, joiners and variation selectors included', () => {
    expect(firstEmoji('🏝️')).toBe('🏝️')
    expect(firstEmoji('👩‍👩‍👧‍👦')).toBe('👩‍👩‍👧‍👦')
    expect(firstEmoji('👍🏽')).toBe('👍🏽')
    expect(firstEmoji('🇬🇧')).toBe('🇬🇧')
  })
  it('skips text and takes the first emoji', () => {
    expect(firstEmoji('hi 🔥🎉')).toBe('🔥')
  })
  it('finds none in plain text or digits', () => {
    expect(firstEmoji('hello')).toBeNull()
    expect(firstEmoji('2026')).toBeNull()
  })
})
