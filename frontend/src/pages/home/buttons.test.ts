// @vitest-environment happy-dom
import { Leaf } from 'lucide-react'
import { expect, it } from 'vitest'
import type { Capabilities, HomeButtons } from '../../api'
import { EMPTY } from '../../lib/sidebar'
import type { NavLink } from '../../module'
import { CORE_LINKS, modules } from '../../modules'
import { chosen, homeButtons } from './buttons'

const links = [...CORE_LINKS, ...modules.flatMap((m) => m.links ?? [])]
const capsWith = (home_buttons: HomeButtons | null = null, more = {}) =>
  ({ recipes_notebook: 'abc', home_buttons, ...more }) as Capabilities
const names = (caps = capsWith(), from = links, layout = EMPTY) => homeButtons(from, caps, layout).shown.map((p) => p.label)

const USUAL = ['Tasks', 'Email', 'Calendar', 'Notes', 'Plants', 'Cooking', 'Money', 'Habits']

it('has the usual ones together until someone chooses, and offers the rest', () => {
  expect(names()).toEqual(USUAL)
  expect(names(capsWith(), links, { ...EMPTY, order: ['library', 'group:Life', 'group:Daily'] })).toEqual(USUAL)
  const others = homeButtons(links, capsWith(null, { ask: 'local', gdrive_connected: true }), EMPTY).others.map((p) => p.label)
  expect(others.sort()).toEqual(['All items', 'Ask', 'Contacts', 'Drive', 'Journal', 'Notebooks', 'Shopping'])
})

it('leaves out what the sidebar hides, unless it was chosen here', () => {
  const layout = { ...EMPTY, show: { 'link:Email': 'hidden', 'group:Life': 'more' } as const }
  expect(names(capsWith(), links, layout)).toEqual(['Tasks', 'Calendar', 'Notes'])
  expect(names(capsWith({ shown: ['link:Email', 'notes'], hidden: ['link:Tasks', 'link:Calendar'] }), links, layout)).toEqual([
    'Email',
    'Notes',
  ])
})

it('leaves out Cooking until its notebook is made', () => {
  expect(names(capsWith(null, { recipes_notebook: null }))).not.toContain('Cooking')
})

it('shows the ones chosen in their order, then any that came since', () => {
  const now = homeButtons(links, capsWith(), EMPTY)
  const saved = chosen(['link:Journal', 'notes'], now, null)
  expect(names(capsWith(saved))).toEqual(['Journal', 'Notes'])
  const bees: NavLink = { icon: Leaf, label: 'Bees', to: '/bees' }
  expect(names(capsWith(saved), [bees, ...links])).toEqual(['Journal', 'Notes', 'Bees'])
  expect(names(capsWith(), [bees, ...links])).toEqual([...USUAL, 'Bees'])
})

it('can have none at all', () => {
  expect(names(capsWith(chosen([], homeButtons(links, capsWith(), EMPTY), null)))).toEqual([])
})

it('keeps the place of one whose module is off', () => {
  const saved = chosen(['link:Tasks', 'link:Plants', 'notes'], homeButtons(links, capsWith(), EMPTY), null)
  const off = links.filter((l) => l.label !== 'Plants')
  const next = chosen(['notes', 'link:Tasks'], homeButtons(off, capsWith(saved), EMPTY), saved)
  expect(names(capsWith(next), off)).toEqual(['Notes', 'Tasks'])
  expect(names(capsWith(next))).toEqual(['Notes', 'Plants', 'Tasks'])
})
