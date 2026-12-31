/** Adds the measure in the person's own system after each one in the other: "1 cup (240 ml) milk" and "bake at 350°F
 *  (175°C)" for metric, "225g (8 oz) butter" for imperial. A measure already given in both is left alone. */

interface Segment {
  text: string
  /** A conversion added here rather than written in the recipe. */
  added?: boolean
}

const FRACTIONS: Record<string, number> = {
  '½': 0.5,
  '¼': 0.25,
  '¾': 0.75,
  '⅓': 1 / 3,
  '⅔': 2 / 3,
  '⅛': 0.125,
  '⅜': 0.375,
  '⅝': 0.625,
  '⅞': 0.875,
}
const VULGAR = '½¼¾⅓⅔⅛⅜⅝⅞'
const NUM = String.raw`(?:\d{1,3}(?:,\d{3})+(?![\d,])|\d+\s+and\s+\d+/\d+|\d+(?:\.\d+)?\s+\d+/\d+|\d+/\d+|\d*[${VULGAR}]|\d+(?:\.\d+)?)`
const RANGE = String.raw`${NUM}(?:\s*(?:-|–|to)\s*${NUM})?`

type Kind = 'mass' | 'volume' | 'length'
interface Unit {
  pattern: string
  kind: Kind
  metric: boolean
  /** Grams, millilitres or centimetres in one of this unit. */
  base: number
}

const UNITS: Unit[] = [
  { pattern: String.raw`fl\.?\s?oz\.?|fluid\s+ounces?`, kind: 'volume', metric: false, base: 29.57 },
  { pattern: String.raw`ounces?|oz\.?`, kind: 'mass', metric: false, base: 28.35 },
  { pattern: String.raw`pounds?|lbs?\.?`, kind: 'mass', metric: false, base: 453.6 },
  { pattern: String.raw`sticks?(?=\s+(?:of\s+)?(?:\w+\s+)?butter)`, kind: 'mass', metric: false, base: 113 },
  { pattern: String.raw`cups?`, kind: 'volume', metric: false, base: 240 },
  { pattern: String.raw`pints?`, kind: 'volume', metric: false, base: 473 },
  { pattern: String.raw`quarts?|qts?\.?`, kind: 'volume', metric: false, base: 946 },
  { pattern: String.raw`inch(?:es)?|in\.`, kind: 'length', metric: false, base: 2.54 },
  { pattern: String.raw`kilograms?|kilos?|kg`, kind: 'mass', metric: true, base: 1000 },
  { pattern: String.raw`grams?|gr?`, kind: 'mass', metric: true, base: 1 },
  { pattern: String.raw`millilit(?:re|er)s?|ml`, kind: 'volume', metric: true, base: 1 },
  { pattern: String.raw`decilit(?:re|er)s?|dl`, kind: 'volume', metric: true, base: 100 },
  { pattern: String.raw`lit(?:re|er)s?|l`, kind: 'volume', metric: true, base: 1000 },
  { pattern: String.raw`centimet(?:re|er)s?|cm`, kind: 'length', metric: true, base: 1 },
]

const MEASURE = new RegExp(String.raw`(?<![\w/.,])(${RANGE})\s*-?\s*(${UNITS.map((u) => u.pattern).join('|')})(?![a-z])`, 'gi')
const TEMPERATURE = /(?<![\w/.])(\d{2,3})\s*(?:°\s*|º\s*|degrees?\s+)?(F|C|Fahrenheit|Celsius)\b|(?<![\w/.])(\d{3})\s*°(?!\s*[CFcf])/g

const DEGREES = String.raw`(?:°\s?|º\s?|degrees?\s+)?`
const METRIC_UNITS = String.raw`(?:kg|g|grams?|ml|l|lit(?:re|er)s?|cm|${DEGREES}C)\b`
// Spoons count as the imperial side of a gram or millilitre amount: "3 tablespoons (26g) salt".
const IMPERIAL_UNITS = String.raw`(?:oz|ounces?|lbs?|pounds?|cups?|fl\.?\s?oz|pints?|quarts?|sticks?|tbsps?|tsps?|tablespoons?|teaspoons?|in(?:ch(?:es)?)?\b|"|${DEGREES}F)`
const GIVEN = String.raw`(?:about\s+|approx\.?\s+|~\s*)?[\d${VULGAR}][\d${VULGAR}.,/\s-]*\s*`

function alreadyBoth(before: string, after: string, metric: boolean): boolean {
  const other = metric ? IMPERIAL_UNITS : METRIC_UNITS
  return (
    new RegExp(String.raw`^\s*(?:\/|\(|or\s|,)\s*${GIVEN}${other}`, 'i').test(after.slice(0, 24)) ||
    new RegExp(String.raw`${GIVEN}${other}\s*(?:\)\s*)?[/(]\s*$`, 'i').test(before.slice(-24))
  )
}

function parseNumber(s: string): number {
  s = s.trim().replace(/,(?=\d{3})/g, '')
  const and = s.match(/^(\d+)\s+and\s+(\d+)\/(\d+)$/)
  if (and) return +and[1] + +and[2] / +and[3]
  const mixed = s.match(/^(\d+(?:\.\d+)?)\s+(\d+)\/(\d+)$/)
  if (mixed) return +mixed[1] + +mixed[2] / +mixed[3]
  const frac = s.match(/^(\d+)\/(\d+)$/)
  if (frac) return +frac[1] / +frac[2]
  const vulgar = s.match(new RegExp(`^(\\d*)([${VULGAR}])$`))
  if (vulgar) return (vulgar[1] ? +vulgar[1] : 0) + FRACTIONS[vulgar[2]]
  return parseFloat(s)
}

function parseRange(s: string): number[] {
  const parts = s.split(/\s*(?:-|–|\bto\b)\s*/).filter(Boolean)
  return parts.map(parseNumber).filter((n) => !Number.isNaN(n))
}

const roundTo = (n: number, step: number) => Math.max(step, Math.round(n / step) * step)
const trim = (n: number) => String(+n.toFixed(1))

function cupFraction(cups: number): string {
  const whole = Math.floor(cups)
  const rest = cups - whole
  const options: [number, string][] = [
    [0, ''],
    [0.25, '¼'],
    [1 / 3, '⅓'],
    [0.5, '½'],
    [2 / 3, '⅔'],
    [0.75, '¾'],
    [1, ''],
  ]
  const [value, glyph] = options.reduce((a, b) => (Math.abs(b[0] - rest) < Math.abs(a[0] - rest) ? b : a))
  const w = whole + (value === 1 ? 1 : 0)
  return `${w || ''}${w && glyph ? ' ' : ''}${glyph}` || '0'
}

function toImperial(kind: Kind, values: number[]): string {
  const max = Math.max(...values)
  const join = (f: (v: number) => string, unit: string) => `${values.map(f).join('–')} ${unit}`
  if (kind === 'mass') {
    if (max >= 900) return join((g) => trim(g / 453.6), 'lb')
    return join((g) => trim(g < 115 ? roundTo(g / 28.35, 0.5) : Math.round(g / 28.35)), 'oz')
  }
  if (kind === 'volume') {
    if (max < 45) return join((ml) => trim(roundTo(ml / 15, 0.5)), 'tbsp')
    const cups = values.map((ml) => ml / 240)
    return `${cups.map(cupFraction).join('–')} ${Math.max(...cups) > 1.1 ? 'cups' : 'cup'}`
  }
  return join((cm) => trim(roundTo(cm / 2.54, 0.5)), 'in')
}

function toMetric(kind: Kind, values: number[]): string {
  const max = Math.max(...values)
  const join = (f: (v: number) => string, unit: string) => `${values.map(f).join('–')} ${unit}`
  if (kind === 'mass') {
    if (max >= 1000) return join((g) => trim(g / 1000), 'kg')
    return join((g) => String(roundTo(g, g < 250 ? 5 : 10)), 'g')
  }
  if (kind === 'volume') {
    if (max >= 1000) return join((ml) => trim(ml / 1000), 'litres')
    return join((ml) => String(roundTo(ml, ml < 250 ? 5 : 10)), 'ml')
  }
  return join((cm) => trim(roundTo(cm, 0.5)), 'cm')
}

function convertTemperature(value: number, fahrenheit: boolean): string {
  if (fahrenheit) return `${roundTo(((value - 32) * 5) / 9, 5)}°C`
  const f = (value * 9) / 5 + 32
  return `${roundTo(f, f >= 250 ? 25 : 5)}°F`
}

type Group = 'amount' | 'length' | 'temperature'

interface Found {
  start: number
  end: number
  added: string
  metric: boolean
  /** Weights and volumes are one group, since recipes pair them: "1 cup (200 g) sugar". */
  group: Group
  /** Already paired with its other measure right beside it. */
  paired?: boolean
}

// Below these a conversion says nothing useful: "4 g (0.5 oz)".
const SMALLEST: Record<Kind, number> = { mass: 14, volume: 10, length: 0 }

function sentences(line: string): [number, number][] {
  const out: [number, number][] = []
  let start = 0
  for (const m of line.matchAll(/[.!?;](?=\s+[A-Z])/g)) {
    out.push([start, m.index! + 1])
    start = m.index! + 1
  }
  out.push([start, line.length])
  return out
}

/** The line split into its own text and the conversions added after each measure. */
export function withConversions(line: string, wanted: 'metric' | 'imperial'): Segment[] {
  const found: Found[] = []
  for (const m of line.matchAll(MEASURE)) {
    const unit = UNITS.find((u) => new RegExp(`^(?:${u.pattern.replace(/\(\?=.*\)$/, '')})$`, 'i').test(m[2]))
    const values = parseRange(m[1])
    if (!unit || !values.length) continue
    const start = m.index!
    const end = start + m[0].length
    const base = values.map((v) => v * unit.base)
    found.push({
      paired: alreadyBoth(line.slice(0, start), line.slice(end), unit.metric) || Math.max(...base) < SMALLEST[unit.kind],
      start,
      end,
      added: unit.metric ? toImperial(unit.kind, base) : toMetric(unit.kind, base),
      metric: unit.metric,
      group: unit.kind === 'length' ? 'length' : 'amount',
    })
  }
  for (const m of line.matchAll(TEMPERATURE)) {
    const value = +(m[1] ?? m[3])
    const fahrenheit = m[3] ? true : /^f/i.test(m[2])
    if (fahrenheit ? value < 150 || value > 550 : value < 40 || value > 300) continue
    const start = m.index!
    const end = start + m[0].length
    if (found.some((f) => start < f.end && end > f.start)) continue
    found.push({
      start,
      end,
      added: convertTemperature(value, fahrenheit),
      metric: !fahrenheit,
      group: 'temperature',
      paired: alreadyBoth(line.slice(0, start), line.slice(end), !fahrenheit),
    })
  }
  // A sentence that already gives both systems for a kind of measure ("¾ cup (1½ sticks; 169 g) butter") needs
  // none added for it.
  const given = found.slice()
  const keep = given.filter((f) => {
    if (f.paired || f.metric === (wanted === 'metric')) return false
    const [from, to] = sentences(line).find(([a, b]) => f.start >= a && f.start < b)!
    return !given.some((o) => o.group === f.group && o.metric !== f.metric && o.start >= from && o.start < to)
  })
  found.length = 0
  found.push(...keep.sort((a, b) => a.start - b.start))

  const out: Segment[] = []
  let at = 0
  for (const f of found) {
    out.push({ text: line.slice(at, f.end) }, { text: ` (${f.added})`, added: true })
    at = f.end
  }
  if (at < line.length) out.push({ text: line.slice(at) })
  return out.filter((s) => s.text)
}
