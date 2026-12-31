import { describe, expect, it } from 'vitest'
import { headline, money, parseMoney } from './format'

describe('money', () => {
  it('drops pence unless asked and there are some', () => {
    expect(money(123456)).toBe('£1,235')
    expect(money(123456, 'GBP', true)).toBe('£1,234.56')
    expect(money(120000, 'GBP', true)).toBe('£1,200.00')
    expect(money(-1099, 'GBP', true)).toBe('-£10.99')
  })
  it('reads what people type', () => {
    expect(parseMoney('£1,200')).toBe(120000)
    expect(parseMoney('12.5')).toBe(1250)
    expect(parseMoney('abc')).toBeNull()
    expect(parseMoney('')).toBeNull()
  })
  it('says how the month stands', () => {
    expect(headline(45000, 3000, 15, 'GBP')).toBe('About £30 a day for the next 15 days.')
    expect(headline(0, 0, 5, 'GBP')).toBe('Everything this month is spoken for.')
    expect(headline(-2000, 0, 5, 'GBP')).toBe('£20 over this month’s plan.')
  })
})
