// @vitest-environment happy-dom
import { Leaf } from 'lucide-react'
import { expect, it } from 'vitest'
import type { Capabilities } from '../../api'
import { EMPTY } from '../../lib/sidebar'
import type { NavLink } from '../../module'
import { CORE_LINKS, modules } from '../../modules'
import { placeRows } from './rows'

const caps = { recipes_notebook: 'abc' } as Capabilities
const links = [...CORE_LINKS, ...modules.flatMap((m) => m.links ?? [])]
const names = (from: NavLink[], layout = EMPTY, c = caps) =>
  placeRows(from, c, layout).map((r) => [r.name, ...r.places.map((p) => p.label)])

const DAILY = ['Daily', 'Tasks', 'Email', 'Calendar', 'Notes']

it('has two rows in a set order, whatever order the sidebar is in, without Journal', () => {
  const life = ['Life', 'Plants', 'Cooking', 'Money', 'Habits']
  expect(names(links)).toEqual([DAILY, life])
  expect(names(links, { ...EMPTY, order: ['library', 'group:Life', 'group:Daily'] })).toEqual([DAILY, life])
})

it('leaves out what the sidebar hides, and a row with nothing in it', () => {
  const show = { 'link:Email': 'hidden', 'group:Life': 'more' } as const
  expect(names(links, { ...EMPTY, show })).toEqual([['Daily', 'Tasks', 'Calendar', 'Notes']])
})

it('leaves out Cooking until its notebook is made', () => {
  expect(names(links, EMPTY, {} as Capabilities)[1]).toEqual(['Life', 'Plants', 'Money', 'Habits'])
})

it('puts links that don’t say where at the end of Life, in the order they came', () => {
  const own = ['Bees', 'Allotment'].map((label): NavLink => ({ icon: Leaf, label, to: `/${label}` }))
  expect(names([...own, ...links])[1]).toEqual(['Life', 'Plants', 'Cooking', 'Money', 'Habits', 'Bees', 'Allotment'])
})
