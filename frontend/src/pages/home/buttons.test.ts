// @vitest-environment happy-dom
import { Leaf } from 'lucide-react'
import { expect, it } from 'vitest'
import type { Capabilities } from '../../api'
import { EMPTY } from '../../lib/sidebar'
import type { NavLink } from '../../module'
import { CORE_LINKS, modules } from '../../modules'
import { homeButtons } from './buttons'

const caps = { recipes_notebook: 'abc' } as Capabilities
const links = [...CORE_LINKS, ...modules.flatMap((m) => m.links ?? [])]
const names = (from: NavLink[], layout = EMPTY, c = caps) => homeButtons(from, c, layout).map((p) => p.label)

const USUAL = ['Tasks', 'Email', 'Calendar', 'Notes', 'Plants', 'Cooking', 'Money', 'Habits']

it('keeps a set order, whatever order the sidebar is in, without Journal, Contacts or Shopping', () => {
  expect(names(links)).toEqual(USUAL)
  expect(names(links, { ...EMPTY, order: ['library', 'group:Life', 'group:Daily'] })).toEqual(USUAL)
})

it('leaves out what the sidebar hides or keeps under More', () => {
  const show = { 'link:Email': 'hidden', 'group:Life': 'more' } as const
  expect(names(links, { ...EMPTY, show })).toEqual(['Tasks', 'Calendar', 'Notes'])
})

it('leaves out Cooking until its notebook is made', () => {
  expect(names(links, EMPTY, {} as Capabilities)).toEqual(USUAL.filter((n) => n !== 'Cooking'))
})

it('puts links that don’t say where last, in the order they came', () => {
  const own = ['Bees', 'Allotment'].map((label): NavLink => ({ icon: Leaf, label, to: `/${label}` }))
  expect(names([...own, ...links])).toEqual([...USUAL, 'Bees', 'Allotment'])
})
