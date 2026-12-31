import { describe, expect, it } from 'vitest'
import { baseServings, scaleLine } from './scale'

describe('scaleLine', () => {
  it.each([
    ['2 cups flour', 1.5, '3 cups flour'],
    ['1 ½ tsp salt', 2, '3 tsp salt'],
    ['1/2 cup milk', 0.5, '¼ cup milk'],
    ['225g butter', 2, '450g butter'],
    ['350 ml water', 1.5, '525 ml water'],
    ['2-3 cloves garlic', 2, '4-6 cloves garlic'],
    ['3 eggs', 2, '6 eggs'],
    ['2 cups sugar', 0.5, '1 cup sugar'],
    ['1 cup (240 ml) milk', 2, '2 cups (480 ml) milk'],
    ['1 (28-ounce) can tomatoes', 2, '2 (28-ounce) can tomatoes'],
    ['Grease a 20cm tin', 2, 'Grease a 20cm tin'],
    ['Salt, to taste', 3, 'Salt, to taste'],
    ['1,000ml stock', 2, '2000ml stock'],
    ['1,5 l stock', 2, '3 l stock'],
    ['200g/7oz butter', 2, '400g/14oz butter'],
    ['300ml/½ pint milk', 2, '600ml/1 pint milk'],
    ['2 x 400g tins chickpeas', 2, '4 x 400g tins chickpeas'],
    ['2 x 400g/14oz tins chickpeas', 2, '4 x 400g/14oz tins chickpeas'],
    ['1 (400g) can tomatoes', 2, '2 (400g) can tomatoes'],
    ['2 eggs, about 50g each', 2, '4 eggs, about 50g each'],
    ['1.2 kg beef', 2, '2.4 kg beef'],
    ['½ litre cream', 0.5, '¼ litre cream'],
  ])('%s × %s', (line, factor, expected) => {
    expect(scaleLine(line, factor)).toBe(expected)
  })
})

describe('baseServings', () => {
  it('reads serves and makes', () => {
    expect(baseServings([{ label: 'Serves', value: '4 people' }])).toBe(4)
    expect(baseServings([{ label: 'Makes', value: '12 cookies' }])).toBe(12)
    expect(baseServings([{ label: 'Prep', value: '10 min' }])).toBeNull()
  })
})
