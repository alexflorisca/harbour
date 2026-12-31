import { describe, expect, it } from 'vitest'
import { looksLikeMarkdown, tidyMarkdown } from './markdown'

describe('looksLikeMarkdown', () => {
  it.each([
    '# Shopping\nMilk',
    'Some notes\n\n## Next steps\nCall Sam',
    '- [ ] buy milk\n- [x] eggs',
    '- apples\n- pears',
    '1. Preheat the oven\n2. Mix',
    '```\ncode\n```',
    '> quoted words',
    '| Name | Age |\n| --- | --- |\n| Sam | 4 |',
    'This is **important** to remember',
    'See [the docs](https://example.com/docs)',
    'Run `pnpm build` first',
  ])('formats %j', (text) => expect(looksLikeMarkdown(text)).toBe(true))

  it.each([
    'Just a sentence.',
    'https://example.com/a_b_c',
    '5 * 3 = 15 and 2 * 4 = 8',
    '- one dash line',
    'Prices: £3 - £5',
    '#hashtag in a tweet',
    'Dear Sam,\n\nThanks for the photos.\n\nAlex',
  ])('leaves %j as it is', (text) => expect(looksLikeMarkdown(text)).toBe(false))
})

describe('tidyMarkdown', () => {
  it('drops escapes nobody needs and extra blank lines', () => {
    expect(tidyMarkdown('5 \\* 3 and snake\\_case\n\n\n\n| A |\n\n\n')).toBe('5 * 3 and snake_case\n\n| A |')
  })
  it('keeps escapes that stop text turning bold', () => {
    expect(tidyMarkdown('\\*\\*not bold\\*\\*')).toBe('\\*\\*not bold\\*\\*')
  })
})
