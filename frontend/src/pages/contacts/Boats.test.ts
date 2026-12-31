import { expect, it } from 'vitest'
import { fleet } from './Boats'

const long = ['Bartholomew', 'Maximiliana', 'Christopher', 'Evangelines', 'Alexandrina']
const short = ['Sam', 'Lee', 'Kim', 'Jo', 'Bea']

it.each([
  [short, 80, 700],
  [short, 192, 848],
  [long, 192, 848],
  [short, 402, 900],
  [long, 402, 900],
  [long, 880, 1440],
  [short, 200, 500],
])('keeps every boat clear of the others and in the water: %s, %i wide and %i high', (names, side, h) => {
  const v = { side, h, right: side + 736, horizon: Math.round(h * 0.8) }
  for (let many = 1; many <= names.length; many++) {
    const boats = fleet(names.slice(0, many), v).map((b) => {
      const { i } = b
      const half = (b.size * (35 + Math.max(38, names[i].length * (names[i].length > 8 ? 10.5 : 12) * 0.6 + 12))) / 2
      return { i, left: b.x - half, right: b.x + half, top: b.down - 54 * b.size, foot: b.down + 18 * b.size, down: b.down, size: b.size }
    })
    expect(boats.length).toBeGreaterThanOrEqual(Math.min(many, 4))
    boats.forEach((a, n) => {
      const from = a.i % 2 ? v.right : 0
      if (names === short) expect(a.size).toBeGreaterThanOrEqual(0.7)
      expect(a.left).toBeGreaterThanOrEqual(from - 1)
      expect(a.right).toBeLessThanOrEqual(from + side + 1)
      expect(a.down).toBeGreaterThanOrEqual(0)
      expect(a.foot).toBeLessThanOrEqual(h - v.horizon)
      for (const b of boats.slice(n + 1))
        expect(a.right <= b.left + 1 || b.right <= a.left + 1 || a.foot <= b.top || b.foot <= a.top).toBe(true)
    })
  }
})
