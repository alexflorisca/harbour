import { expect, test } from 'vitest'
import { withoutHeading } from './ItemRow'

const preview = 'Fern & Tile · 20 May 2026 · £186.00\nWhite tiles, 6 boxes — £162.00'

test('a receipt named after its shop goes straight to what was bought', () => {
  expect(withoutHeading({ title: 'Fern & Tile · £186.00', tags: ['receipt'], preview })).toBe('White tiles, 6 boxes — £162.00')
})

test('a receipt with a name of its own still says where it’s from', () => {
  expect(withoutHeading({ title: 'Bathroom tiles', tags: ['receipt'], preview })).toBe(preview)
})

test('an ordinary note is left as it is', () => {
  expect(withoutHeading({ title: 'Fern & Tile', tags: [], preview })).toBe(preview)
})
