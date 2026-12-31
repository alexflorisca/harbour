// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest'
import { CORE_LINKS } from '../modules'
import { arrange, EMPTY, ordered, placed, sidebarEntries, upgraded } from './sidebar'

const usual = ['home', 'ask', 'tasks', 'link:Recipes', 'pinned', 'library', 'contacts']

describe('ordered', () => {
  it('keeps the usual order with nothing chosen', () => {
    expect(ordered(usual, EMPTY)).toEqual(usual)
  })

  it('follows the order chosen', () => {
    const order = ['library', 'tasks', 'home', 'ask', 'link:Recipes', 'pinned', 'contacts']
    expect(ordered(usual, { ...EMPTY, order })).toEqual(order)
  })

  it('puts entries the order has not met after the one that usually comes before them', () => {
    // Recipes arrived (its module was turned on) after the order was saved.
    const order = ['contacts', 'tasks', 'home', 'ask', 'pinned', 'library']
    expect(ordered(usual, { ...EMPTY, order })).toEqual(['contacts', 'tasks', 'link:Recipes', 'home', 'ask', 'pinned', 'library'])
  })

  it('puts a new first entry first, and drops ones that are gone', () => {
    const order = ['tasks', 'link:Gone', 'ask', 'link:Recipes', 'pinned', 'library', 'contacts']
    expect(ordered(usual, { ...EMPTY, order })).toEqual(['home', 'tasks', 'ask', 'link:Recipes', 'pinned', 'library', 'contacts'])
  })
})

describe('arrange', () => {
  it('splits entries between the sidebar, More and hidden, each in order', () => {
    const layout = { ...EMPTY, show: { contacts: 'more', pinned: 'more', ask: 'hidden' } as const }
    expect(arrange(usual, layout)).toEqual({
      main: ['home', 'tasks', 'link:Recipes', 'library'],
      more: ['pinned', 'contacts'],
      hidden: ['ask'],
    })
  })
})

describe('upgraded', () => {
  it('puts Daily where Tasks was and Life where Household was, keeping what was hidden', () => {
    const old = {
      order: ['home', 'library', 'tasks', 'link:Email', 'link:Habits', 'group:Household', 'contacts', 'pinned'],
      show: { contacts: 'hidden', 'link:Journal': 'hidden', 'link:Email': 'more', pinned: 'more' },
      display: { 'group:Household': 'section' },
      group: {},
    } as const
    const layout = upgraded({ ...old, order: [...old.order] })
    const now = ['home', 'group:Daily', 'group:Life', 'pinned', 'library']
    expect(ordered(now, layout)).toEqual(['home', 'library', 'group:Daily', 'group:Life', 'pinned'])
    expect(layout.show).toEqual({ 'link:Contacts': 'hidden', 'link:Journal': 'hidden', pinned: 'more' })
    expect(layout.display).toEqual({ 'group:Life': 'section' })
    expect(upgraded(layout)).toEqual(layout)
  })
})

describe('placed', () => {
  const where = (layout: Partial<typeof EMPTY>) => placed(CORE_LINKS, { ...EMPTY, ...layout }).map((l) => [l.label, l.group])

  it('has the usual groups until a page is moved', () => {
    expect(where({})).toEqual([['Tasks', 'Daily'], ['Contacts', 'Daily'], ['Shopping', 'Life']])
  })

  it('moves pages between groups, out of them, and within them', () => {
    expect(where({ group: { 'link:Tasks': '', 'link:Shopping': 'Daily' }, order: ['link:Shopping', 'link:Contacts'] })).toEqual([
      ['Tasks', undefined],
      ['Shopping', 'Daily'],
      ['Contacts', 'Daily'],
    ])
  })

  it('makes a page on its own an entry, and drops a group with nothing in it', () => {
    const ids = sidebarEntries(placed(CORE_LINKS, { ...EMPTY, group: { 'link:Shopping': '' } }), undefined).map((e) => e.id)
    expect(ids).toEqual(['home', 'group:Daily', 'link:Shopping', 'pinned', 'library', 'searches', 'tags'])
  })
})
