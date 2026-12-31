import { expect, it } from 'vitest'
import { fleet, row } from './Boats'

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
  const v = { side, h, right: side + 736, horizon: Math.round(h * 0.8), grow: Math.max(1, Math.min(side / 420, h / 950, 1.6)) }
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

it.each([
  [short, 480],
  [long, 480],
  [long, 968],
])('lays them in one row across a band: %s, %i wide', (names, w) => {
  for (let many = 1; many <= names.length; many++) {
    const boats = row(names.slice(0, many), w).map(({ i, x, size, down }) => {
      const half = (size * (35 + Math.max(38, names[i].length * (names[i].length > 8 ? 10.5 : 12) * 0.6 + 12))) / 2
      return { left: x - half, right: x + half, foot: down + 18 * size, size }
    })
    expect(boats).toHaveLength(many)
    boats.forEach((b, n) => {
      expect(b.size).toBeGreaterThanOrEqual(0.65)
      expect(b.left).toBeGreaterThanOrEqual(n ? boats[n - 1].right : 0)
      expect(b.right).toBeLessThanOrEqual(w)
      // The middle of the page starts 72 pixels below the horizon.
      expect(b.foot).toBeLessThanOrEqual(72)
    })
  }
})
