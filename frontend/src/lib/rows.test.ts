import { expect, test } from 'vitest'
import { toward, type Way } from './rows'

/** Boxes laid out as on a page, by name: left, top, width, height. */
const laidOut = (boxes: Record<string, [number, number, number, number]>) => {
  const all = Object.entries(boxes).map(([name, [left, top, width, height]]) => ({
    name,
    getBoundingClientRect: () => ({ left, top, right: left + width, bottom: top + height }),
  }))
  return (from: string, way: Way) =>
    toward(
      way,
      all.find((b) => b.name === from)!,
      all,
    )?.name ?? null
}

test('a list is a line of rows, and there is nothing to either side', () => {
  const go = laidOut({ a: [0, 0, 300, 40], b: [0, 40, 300, 60], c: [0, 100, 300, 40] })
  expect(go('a', 'ArrowDown')).toBe('b')
  expect(go('b', 'ArrowDown')).toBe('c')
  expect(go('c', 'ArrowUp')).toBe('b')
  expect(go('c', 'ArrowDown')).toBeNull()
  expect(go('a', 'ArrowUp')).toBeNull()
  expect(go('b', 'ArrowRight')).toBeNull()
})

test('a grid keeps to the column, and to the nearest card in a short last line', () => {
  const go = laidOut({
    a: [0, 0, 90, 100],
    b: [100, 0, 90, 100],
    c: [200, 0, 90, 100],
    d: [0, 110, 90, 140],
    e: [100, 110, 90, 100],
  })
  expect(go('b', 'ArrowDown')).toBe('e')
  expect(go('c', 'ArrowDown')).toBe('e')
  expect(go('d', 'ArrowUp')).toBe('a')
  expect(go('a', 'ArrowRight')).toBe('b')
  expect(go('e', 'ArrowLeft')).toBe('d')
  // The end of a line isn't the start of the next.
  expect(go('c', 'ArrowRight')).toBeNull()
})

test('columns side by side are lists of their own', () => {
  const go = laidOut({ a: [0, 0, 200, 40], b: [0, 40, 200, 40], x: [300, 10, 200, 40], y: [300, 50, 200, 40] })
  expect(go('a', 'ArrowDown')).toBe('b')
  expect(go('x', 'ArrowDown')).toBe('y')
  expect(go('y', 'ArrowLeft')).toBe('b')
})
