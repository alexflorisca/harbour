import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { nameOf, stillTo } from './ReceiptSlip'

const slip = { shop: 'Fern & Tile', day: '2026-05-20', total: '£186.00', return_by: '', warranty_until: '', lines: [], more: 0 }

beforeEach(() => void vi.useFakeTimers({ now: new Date(2026, 5, 10, 15) }))
afterEach(() => void vi.useRealTimers())

test('a receipt goes by its shop, unless it was given a name', () => {
  expect(nameOf('Fern & Tile · £186.00', slip)).toBe('Fern & Tile')
  expect(nameOf('Bathroom tiles', slip)).toBe('Bathroom tiles')
  expect(nameOf('Receipt', { ...slip, shop: '', total: '' })).toBe('Receipt')
})

test('only dates there is still time for are shown, today included', () => {
  expect(stillTo({ ...slip, return_by: '2026-06-09', warranty_until: '2028-06-01' })).toEqual(['Warranty until 1 Jun 2028'])
  expect(stillTo({ ...slip, return_by: '2026-06-10' })).toEqual(['Return by today'])
  expect(stillTo({ ...slip, return_by: 'within a month' })).toEqual([])
})
