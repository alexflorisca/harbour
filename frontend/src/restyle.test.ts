import { expect, it } from 'vitest'
import css from './index.css?raw'

// `:root:has(…) … > *` makes the browser restyle every element whenever anything is added to the page, which made
// typing a reply lag on phones. The last part has to name what it styles.
it('has no rule on the whole page that ends in “*”', () => {
  const rules = css.replace(/\/\*[\s\S]*?\*\//g, '')
  const selectors = [...rules.matchAll(/([^{};]+)\{/g)].map((m) => m[1].trim())
  const whole = selectors.filter((s) => s.includes(':root:has('))
  expect(whole.length).toBeGreaterThan(0)
  expect(whole.filter((s) => /[\s>+~]\*$/.test(s))).toEqual([])
})
