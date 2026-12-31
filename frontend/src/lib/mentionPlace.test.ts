import { expect, it } from 'vitest'
import { placeList } from './mentionPlace'

const list = { height: 290, row: 40, edge: 5 }
const phone = { top: 24, bottom: 498, width: 394 }
const at = (top: number, more = {}) => ({ left: 20, right: 36, top, bottom: top + 24, followed: false, ...more })

it('opens beside the name, its first choice level with it', () => {
  const p = placeList(at(100), list, phone)
  expect(p).toEqual({ left: 68, top: 87, width: 288, height: 290 })
  // Halfway down the first row is halfway down the line.
  expect(p.top + 5 + 20).toBe(112)
})

it('stays level with less room below, and shows that there is more', () => {
  const p = placeList(at(320), list, phone)
  expect(p.top).toBe(307)
  expect(p.height).toBe(10 + 3.5 * 40)
})

it('moves up only as far as it must at the bottom, and stays on the screen at the top', () => {
  const p = placeList(at(470), list, phone)
  expect(p.top + p.height).toBe(490)
  expect(p.height).toBe(150)
  // A short list is shown whole.
  expect(placeList(at(470), { ...list, height: 90 }, phone)).toMatchObject({ top: 400, height: 90 })
  expect(placeList(at(10), list, phone).top).toBe(32)
})

it('keeps still while a few letters are typed, and never covers them', () => {
  const lefts = [36, 44, 52, 60, 80, 100].map((right) => placeList(at(100, { right }), list, phone).left)
  expect(lefts).toEqual([68, 68, 68, 116, 116, 116])
})

it('goes under the line without room beside it, or over it when there is more room there', () => {
  const late = { left: 240, right: 256 }
  expect(placeList(at(100, late), list, phone)).toEqual({ left: 98, top: 130, width: 288, height: 290 })
  const over = placeList(at(440, late), list, phone)
  expect(over.top + over.height).toBe(434)
  expect(over.height).toBe(290)
  // Words after the cursor aren't covered.
  expect(placeList(at(100, { followed: true }), list, phone).top).toBe(130)
})

it('fits a very low screen', () => {
  for (const top of [30, 80, 120])
    for (const left of [20, 240]) {
      const p = placeList(at(top, { left, right: left + 16 }), list, { top: 0, bottom: 170, width: 394 })
      expect(p.top).toBeGreaterThanOrEqual(8)
      expect(p.top + p.height).toBeLessThanOrEqual(162)
      expect(p.height).toBeGreaterThanOrEqual(50)
    }
})
