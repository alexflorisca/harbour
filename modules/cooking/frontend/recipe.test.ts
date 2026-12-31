// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest'
import { isBlankRecipe, parseRecipe, splitQuantity } from './recipe'

const NOTE =
  '<img src="/api/files/abc/content" alt="Cake">' +
  '<p><strong>Makes</strong> 8 slices · <strong>Prep</strong> 20 min · <strong>Cook</strong> 1 hr 5 min</p>' +
  '<p><em>A zesty loaf.</em></p>' +
  '<h2>Ingredients</h2><h3>Cake</h3><ul><li><p>225g butter</p></li><li><p>4 eggs</p></li></ul>' +
  '<h3>Drizzle</h3><ul><li><p>1 lemon</p></li></ul>' +
  '<h2>Method</h2><ol><li><p>Beat the butter.</p></li><li><p>Bake.</p></li></ol>' +
  '<h2>Notes</h2><p>Keeps for 3 days.</p>' +
  '<p>From <a href="https://bakes.example/lemon">bakes.example</a>, by Mary</p>'

describe('parseRecipe', () => {
  it('reads every part of a recipe note', () => {
    const r = parseRecipe(NOTE)!
    expect(r.image).toBe('/api/files/abc/content')
    expect(r.facts).toEqual([
      { label: 'Makes', value: '8 slices' },
      { label: 'Prep', value: '20 min' },
      { label: 'Cook', value: '1 hr 5 min' },
    ])
    expect(r.description).toBe('A zesty loaf.')
    expect(r.ingredients).toEqual([
      { heading: 'Cake', items: ['225g butter', '4 eggs'] },
      { heading: 'Drizzle', items: ['1 lemon'] },
    ])
    expect(r.steps).toEqual([{ heading: '', items: ['Beat the butter.', 'Bake.'] }])
    expect(r.notes).toEqual(['Keeps for 3 days.'])
    expect(r.source).toEqual({ href: 'https://bakes.example/lemon', label: 'bakes.example', by: 'Mary' })
  })

  it('skips the placeholders of an empty recipe and gives up on a note without its sections', () => {
    const empty = parseRecipe(
      '<p><strong>Serves</strong> – · <strong>Prep</strong> –</p><h2>Ingredients</h2><ul><li><p>2 eggs</p></li></ul>',
    )!
    expect(empty.facts).toEqual([])
    expect(parseRecipe('<p>Just some text</p>')).toBeNull()
  })
})

describe('splitQuantity', () => {
  it.each([
    ['2 tsp smoked paprika', '2 tsp'],
    ['100g plain flour', '100g'],
    ['2 and 1/4 cups (281g) flour', '2 and 1/4 cups'],
    ['½ cup peas', '½ cup'],
    ['3 large eggs', '3 large'],
    ['Salt, to taste', ''],
  ])('%s', (line, qty) => {
    expect(splitQuantity(line)[0]).toBe(qty)
  })
})

describe('isBlankRecipe', () => {
  const blank =
    '<p><strong>Serves</strong> – · <strong>Prep</strong> – · <strong>Cook</strong> –</p>' +
    '<h2>Ingredients</h2><ul><li><p></p></li></ul><h2>Method</h2><ol><li><p></p></li></ol><h2>Notes</h2><p></p>'

  it('is one with only the layout it started with, or less', () => {
    expect(isBlankRecipe(blank)).toBe(true)
    expect(isBlankRecipe('<h2>Method</h2><p></p>')).toBe(true)
  })

  it.each([
    ['a serving size', blank.replace('Serves</strong> –', 'Serves</strong> 4')],
    ['an ingredient', blank.replace('<ul><li><p>', '<ul><li><p>2 eggs')],
    ['a note', `${blank}<p>From Nan</p>`],
    ['a heading of its own', `${blank}<h2>Sauce</h2>`],
    ['a line in bold', `${blank}<p><strong>Rest it</strong></p>`],
  ])('is not one with %s', (_, html) => expect(isBlankRecipe(html)).toBe(false))
})
