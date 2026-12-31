// @vitest-environment happy-dom
import { expect, it } from 'vitest'
import { dropAt, type RowBox } from './useDragRows'

// Each row is 20 high: Home, then Daily with two links open in it, Life closed, and More.
const rows = (
  [
    ['home', 'shown'],
    ['group:Daily', 'shown'],
    ['link:Email', 'group:Daily', 'group:Daily'],
    ['link:Calendar', 'group:Daily', 'group:Daily'],
    ['group:Life', 'shown'],
    ['more', 'shown'],
  ] as const
).map(([id, spot, parent], i): RowBox => ({ id, spot, parent, box: { top: i * 20, bottom: i * 20 + 20 } }))
const at = (y: number, from = rows) => {
  const { spot, by } = dropAt(from, y)
  return { spot, by }
}

it('goes before the row whose top half it is over', () => {
  expect(at(5)).toEqual({ spot: 'shown', by: { before: 'home' } })
  expect(at(65)).toEqual({ spot: 'group:Daily', by: { before: 'link:Calendar' } })
})

it('goes first in an open folder from just under its name', () => {
  expect(at(35)).toEqual({ spot: 'group:Daily', by: { before: 'link:Email' } })
})

it('goes last in a folder over its last row, and after the folder past it', () => {
  expect(at(75)).toEqual({ spot: 'group:Daily', by: { after: 'link:Calendar' } })
  expect(at(85)).toEqual({ spot: 'shown', by: { before: 'group:Life' } })
})

it('stays above More, and goes last when there is no More', () => {
  expect(at(95)).toEqual({ spot: 'shown', by: { after: 'group:Life' } })
  expect(at(500)).toEqual({ spot: 'shown', by: { after: 'group:Life' } })
  expect(at(500, rows.slice(0, 4))).toEqual({ spot: 'shown', by: { after: 'group:Daily' } })
})
