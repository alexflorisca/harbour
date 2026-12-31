import { describe, expect, it } from 'vitest'
import { hasLongWord, mainSize, readableSize } from './fit'

describe('email text sizes', () => {
  it('brings small main text up to the reading size, times the text size setting', () => {
    expect(readableSize(12, 12, 1)).toBe(15)
    expect(readableSize(12, 12, 1.25)).toBe(18.75)
  })

  it('keeps headings bigger than the text, and small print smaller but readable', () => {
    expect(readableSize(24, 12, 1.25)).toBe(30)
    expect(readableSize(13, 12, 1)).toBe(15)
    expect(readableSize(9, 15, 1)).toBe(12)
  })

  it('leaves text the sender hid alone', () => {
    expect(readableSize(1, 14, 1.375)).toBe(1)
  })

  it('takes the main size from where most letters are', () => {
    expect(mainSize([{ size: 28, letters: 40 }, { size: 13, letters: 900 }, { size: 1, letters: 5000 }])).toBe(13)
    expect(mainSize([])).toBe(15)
  })
})

describe('words too long for a column', () => {
  it('tells a web address from a long price', () => {
    expect(hasLongWord(`See https://example.com/${'a1B2c3'.repeat(10)}`, 15, 360)).toBe(true)
    expect(hasLongWord('$0.00000312345678 each', 15, 360)).toBe(false)
  })
})
