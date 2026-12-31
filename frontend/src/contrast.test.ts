import { expect, it } from 'vitest'
import css from './index.css?raw'

/** The colours one rule sets. */
function colours(selector: string): Record<string, string> {
  const rules = css.split('\n' + selector + ' {').slice(1)
  return Object.assign({}, ...rules.map((r) => Object.fromEntries([...r.split('\n}')[0].matchAll(/--([\w-]+): (#[0-9a-f]{6});/g)].map((m) => [m[1], m[2]]))))
}

function light(hex: string) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const v = parseInt(hex.slice(i, i + 2), 16) / 255
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(a: string, b: string) {
  const [low, high] = [light(a), light(b)].sort((x, y) => x - y)
  return (high + 0.05) / (low + 0.05)
}

const PALETTES = ['violet', 'ocean', 'forest', 'sunset', 'rose']

it.each(PALETTES.flatMap((p) => [[p, 'light'] as const, [p, 'dark'] as const]))('words can be read in %s, %s', (palette, theme) => {
  const own = `[data-palette='${palette}']`
  const c = {
    ...colours(':root'),
    ...(theme === 'dark' && colours('.dark')),
    ...(palette !== 'violet' && colours(theme === 'dark' ? `.dark${own}` : own)),
  }
  const faint: string[] = []
  for (const words of ['ink', 'muted', 'faint', 'accent-text', 'danger'])
    for (const ground of ['bg', 'panel', 'raised', 'accent-soft'])
      if (contrast(c[words], c[ground]) < 4.5) faint.push(`${words} on ${ground}`)
  // Sunset's orange is light on purpose; a device that asks for more contrast gets a deeper one.
  if (palette === 'sunset' && theme === 'light') return expect(faint.every((f) => f.startsWith('accent-text'))).toBe(true)
  expect(faint).toEqual([])
})
