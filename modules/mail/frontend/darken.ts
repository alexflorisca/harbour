/**
 * Emails in dark mode. Senders design for a white page, so in dark mode each light background is turned dark and
 * the dark text on it light, keeping every colour's hue: a pale yellow box stays yellow, a blue link stays blue.
 * Backgrounds that are already dark (a brand's header, a button) keep their colours, and so does the text on them.
 * Pictures are left alone.
 */

type Rgba = [number, number, number, number]
type Hsl = [number, number, number]

export function parse(colour: string): Rgba | null {
  const m = colour.match(/rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:[,\s/]+([\d.]+%?))?\s*\)/)
  if (!m) return null
  const a = m[4] === undefined ? 1 : m[4].endsWith('%') ? parseFloat(m[4]) / 100 : parseFloat(m[4])
  return [+m[1], +m[2], +m[3], a]
}

function toHsl([r, g, b]: Rgba): Hsl {
  const [R, G, B] = [r / 255, g / 255, b / 255]
  const max = Math.max(R, G, B)
  const min = Math.min(R, G, B)
  const l = (max + min) / 2
  if (max === min) return [0, 0, l]
  const d = max - min
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min)
  const h = max === R ? (G - B) / d + (G < B ? 6 : 0) : max === G ? (B - R) / d + 2 : (R - G) / d + 4
  return [h * 60, s, l]
}

const css = ([h, s, l]: Hsl, a = 1) =>
  `hsl(${h.toFixed(1)} ${(s * 100).toFixed(1)}% ${(Math.min(1, Math.max(0, l)) * 100).toFixed(1)}%${a < 1 ? ` / ${a}` : ''})`

/** How light a colour looks, 0 to 1, weighing green most as eyes do. */
function lightness([r, g, b]: Rgba) {
  return (0.299 * r + 0.587 * g + 0.114 * b) / 255
}

/** A light background made dark: white becomes the panel's own colour, pale tints become deep ones. */
function darkBackground(c: Rgba, panel: Rgba): string | null {
  if (lightness(c) < 0.5) return null
  const [h, s, l] = toHsl(c)
  if (s < 0.12 && l > 0.94) return css(toHsl(panel), c[3])
  return css([h, s * 0.55, 0.1 + (1 - l) * 0.4], c[3])
}

/** Dark text made light, keeping its hue; grey and black text becomes the page's own ink. */
function lightText(c: Rgba, ink: Rgba): string | null {
  if (lightness(c) >= 0.6) return null
  const [h, s, l] = toHsl(c)
  if (s < 0.15) return css(toHsl(ink).map((v, i) => (i === 2 ? (v as number) - l * 0.35 : v)) as Hsl, c[3])
  return css([h, Math.min(1, s), Math.max(0.68, 1 - l * 0.55)], c[3])
}

/** A light border, such as a divider or a box's edge, made a quiet dark one. */
function darkBorder(c: Rgba): string | null {
  if (lightness(c) < 0.5) return null
  const [h, s, l] = toHsl(c)
  return css([h, s * 0.4, 0.16 + (1 - l) * 0.3], c[3])
}

const SIDES = ['top', 'right', 'bottom', 'left'] as const

/** Recolour a message's document in place. `page` holds the reader's own colours. */
export function darken(doc: Document, page: { panel: string; ink: string; accent: string }) {
  const view = doc.defaultView
  if (!view || !doc.body) return
  const panel = parse(page.panel) ?? [23, 23, 27, 1]
  const ink = parse(page.ink) ?? [236, 236, 241, 1]
  // Read every colour before changing any, since children inherit what their parents end up with.
  const changes: [HTMLElement, string, string][] = []
  const walk = (el: Element, onDarkened: boolean) => {
    if (!(el instanceof view.HTMLElement) || el.tagName === 'IMG') return
    const s = view.getComputedStyle(el)
    let darkened = onDarkened
    const bg = parse(s.backgroundColor)
    if (bg && bg[3] > 0) {
      const next = darkBackground(bg, panel)
      if (next) changes.push([el, 'background-color', next])
      // Text on a background left as it was (a dark header, a coloured button) keeps its colours.
      darkened = next !== null
    }
    if (darkened) {
      const colour = parse(s.color)
      // A link in the browser's default blue takes the reader's accent; any other dark text is lightened.
      const isDefaultLink = el.tagName === 'A' && colour && colour[0] === 0 && colour[1] === 0 && colour[2] === 238
      const next = isDefaultLink ? page.accent : colour && lightText(colour, ink)
      if (next) changes.push([el, 'color', next])
      for (const side of SIDES) {
        if (parseFloat(s.getPropertyValue(`border-${side}-width`)) <= 0) continue
        const b = parse(s.getPropertyValue(`border-${side}-color`))
        const nb = b && darkBorder(b)
        if (nb) changes.push([el, `border-${side}-color`, nb])
      }
    }
    for (const child of el.children) walk(child, darkened)
  }
  walk(doc.body, true)
  for (const [el, prop, value] of changes) el.style.setProperty(prop, value, 'important')
  // The page itself, behind everything the sender didn't colour.
  doc.documentElement.style.setProperty('background-color', page.panel, 'important')
  doc.documentElement.style.setProperty('color', page.ink, 'important')
}
