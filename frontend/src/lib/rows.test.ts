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

test('→ goes in to the buttons on a row that is one big button, and ← back out to it', () => {
  const go = laidOut({
    above: [0, 0, 300, 40],
    row: [0, 40, 300, 40],
    star: [240, 50, 20, 20],
    more: [270, 50, 20, 20],
    below: [0, 80, 300, 40],
  })
  expect(go('row', 'ArrowRight')).toBe('star')
  expect(go('star', 'ArrowRight')).toBe('more')
  expect(go('more', 'ArrowLeft')).toBe('star')
  expect(go('star', 'ArrowLeft')).toBe('row')
  // Up and down go from row to row.
  expect(go('row', 'ArrowDown')).toBe('below')
  expect(go('row', 'ArrowUp')).toBe('above')
})

test('nothing level is only gone to sideways when asked', () => {
  const from = { getBoundingClientRect: () => ({ left: 0, right: 50, top: 0, bottom: 20 }) }
  const lower = { getBoundingClientRect: () => ({ left: 100, right: 150, top: 60, bottom: 80 }) }
  expect(toward('ArrowRight', from, [from, lower])).toBeNull()
  expect(toward('ArrowRight', from, [from, lower], true)).toBe(lower)
})
