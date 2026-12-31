import { describe, expect, it } from 'vitest'
import { withConversions } from './units'

const shown = (line: string, wanted: 'metric' | 'imperial') =>
  withConversions(line, wanted)
    .map((s) => s.text)
    .join('')

describe('withConversions', () => {
  it.each([
    ['100g plain flour', '100g (3.5 oz) plain flour'],
    ['300ml milk', '300ml (1 ¼ cups) milk'],
    ['1 lb. chicken breast', '1 lb. (450 g) chicken breast'],
    ['2 cups chicken broth', '2 cups (480 ml) chicken broth'],
    ['1 1/2 cups all purpose flour', '1 1/2 cups (360 ml) all purpose flour'],
    ['2 and 1/4 cups flour', '2 and 1/4 cups (540 ml) flour'],
    ['1,500 g flour', '1,500 g (3.3 lb) flour'],
    ['1,000ml stock', '1,000ml (4 ¼ cups) stock'],
    ['1.5kg potatoes', '1.5kg (3.3 lb) potatoes'],
    ['1 litre stock', '1 litre (4 ¼ cups) stock'],
    ['1 stick butter', '1 stick (115 g) butter'],
    ['Cut into 1-inch pieces', 'Cut into 1-inch (2.5 cm) pieces'],
    ['Preheat the oven to 180C.', 'Preheat the oven to 180C (350°F).'],
    ['Bake at 425°F for 20 minutes', 'Bake at 425°F (220°C) for 20 minutes'],
    ['preheat to 375°. Whisk', 'preheat to 375° (190°C). Whisk'],
  ])('%s', (line, expected) => {
    // Only what isn't in the person's own units is said in them too.
    expect([shown(line, 'metric'), shown(line, 'imperial')].sort()).toEqual([line, expected].sort())
  })

  it('converts to the units chosen', () => {
    expect(shown('1 lb mince', 'metric')).toBe('1 lb (450 g) mince')
    expect(shown('100g flour', 'imperial')).toBe('100g (3.5 oz) flour')
    expect(shown('1 lb mince', 'imperial')).toBe('1 lb mince')
  })

  it.each([
    '225g/8oz plain flour',
    '3/4 cup (185 ml) water',
    '3 tablespoons (26g) kosher salt',
    '¾ cup (1½ sticks; 169 g) unsalted butter',
    '1½ cups plus 1 Tbsp. (200 g) all-purpose flour',
    '1/2 to 2/3 cup (113g to 152g) hot water',
    'Preheat oven to 400 degrees F (204 C)',
    'Grease two 20cm/8in tins',
    '2 large eggs',
    '1 tsp salt',
    '1 large garlic clove',
  ])('leaves alone: %s', (line) => {
    for (const wanted of ['metric', 'imperial'] as const) expect(withConversions(line, wanted).some((s) => s.added)).toBe(false)
  })
})
