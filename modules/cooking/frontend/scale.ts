/** Rescaling a recipe's ingredient amounts: "2 cups flour" at 1.5× is "3 cups flour". */

const VULGAR: Record<string, number> = {
  '½': 1 / 2,
  '¼': 1 / 4,
  '¾': 3 / 4,
  '⅓': 1 / 3,
  '⅔': 2 / 3,
  '⅛': 1 / 8,
  '⅜': 3 / 8,
  '⅝': 5 / 8,
  '⅞': 7 / 8,
}
const GLYPHS = '½¼¾⅓⅔⅛⅜⅝⅞'
// "1,000" is a thousand; "1,5" is one and a half, as written in much of Europe.
const THOUSANDS = String.raw`\d{1,3}(?:,\d{3})+(?![\d,])`
const NUM = String.raw`(?:${THOUSANDS}|\d+\s+\d+/\d+|\d+\s*[${GLYPHS}]|\d+/\d+|[${GLYPHS}]|\d+(?:[.,]\d+)?)`
// Also straight after a unit and a slash, where UK recipes give the second measure: "200g/7oz butter".
const AMOUNT = new RegExp(String.raw`(?:(?<![\w/.,])|(?<=[a-z]/))(${NUM})(?:(\s*(?:-|–|to)\s*)(${NUM}))?`, 'g')
const UNIT = String.raw`(?:cups?|tbsps?\.?|tablespoons?|tsps?\.?|teaspoons?|kg|g|grams?|kilograms?|ml|millilit(?:re|er)s?|l|lit(?:re|er)s?|oz\.?|ounces?|lbs?\.?|pounds?|fl\.?\s?oz|pints?|quarts?|sticks?|cloves?|cans?|tins?|pinch(?:es)?|handfuls?|slices?|bunch(?:es)?|sprigs?|pieces?)\b`
// Numbers that are sizes rather than amounts: "a 20cm tin", "an 8-inch pan", "28-ounce can".
const SIZE_AFTER = /^\s*(?:-|\s)?(?:cm|mm|inch|in\b|"|%|-ounce|-oz|-inch|°)/i

// The size of each one, which stays when there are more of them: "2 x 400g tins", "1 (400g/14oz) can", "about 50g each".
const TIMES = new RegExp(String.raw`^\s*${NUM}\s*[x×]\s*\S*\s*\(?\s*$`, 'i')
const BRACKET = new RegExp(String.raw`^\s*${NUM}\s*\((?:[^()]*/)?\s*$`)
const PACK = /^[^()]*\)\s*(?:tin|can|jar|pack|packet|bottle|carton|block|bag)s?\b/i
const EACH = new RegExp(String.raw`^\s*${UNIT}\s+each\b`, 'i')
const isSize = (before: string, after: string) =>
  SIZE_AFTER.test(after) || EACH.test(after) || TIMES.test(before) || (BRACKET.test(before) && PACK.test(after))

function parseAmount(s: string): number {
  s = s.trim()
  s = new RegExp(`^${THOUSANDS}$`).test(s) ? s.replaceAll(',', '') : s.replace(',', '.')
  let m = s.match(/^(\d+)\s+(\d+)\/(\d+)$/)
  if (m) return +m[1] + +m[2] / +m[3]
  m = s.match(new RegExp(`^(\\d+)\\s*([${GLYPHS}])$`))
  if (m) return +m[1] + VULGAR[m[2]]
  m = s.match(/^(\d+)\/(\d+)$/)
  if (m) return +m[1] / +m[2]
  if (VULGAR[s] !== undefined) return VULGAR[s]
  return parseFloat(s)
}

const NICE: [number, string][] = [
  [0, ''],
  [1 / 8, '⅛'],
  [1 / 4, '¼'],
  [1 / 3, '⅓'],
  [1 / 2, '½'],
  [2 / 3, '⅔'],
  [3 / 4, '¾'],
  [1, ''],
]

/** An amount written the way a recipe would: fractions for small cup-and-spoon sizes, whole numbers for grams. */
function formatAmount(n: number, large = false): string {
  if (large || n >= 20) return String(Math.round(n >= 100 ? n / 5 : n) * (n >= 100 ? 5 : 1))
  const whole = Math.floor(n)
  const [value, glyph] = NICE.reduce((a, b) => (Math.abs(b[0] - (n - whole)) < Math.abs(a[0] - (n - whole)) ? b : a))
  const w = whole + (value === 1 ? 1 : 0)
  if (!w && !glyph) return n > 0 ? '⅛' : '0'
  return `${w || ''}${glyph}`
}

/** The line with each amount multiplied by factor. Gram and millilitre amounts round to whole numbers. */
export function scaleLine(line: string, factor: number): string {
  if (factor === 1) return line
  return line
    .replace(AMOUNT, (whole, a: string, sep: string | undefined, b: string | undefined, offset: number) => {
      const after = line.slice(offset + whole.length)
      if (isSize(line.slice(0, offset), after)) return whole
      // Only the leading amount and amounts with a unit after them; "Bake for 20 minutes" in a note stays put.
      const leading = !line.slice(0, offset).trim()
      if (!leading && !new RegExp(`^\\s*${UNIT}`, 'i').test(after)) return whole
      const large = /^\s*(?:g|grams?|ml|millilit)/i.test(after)
      // Kilos and litres are written 2.4, not 2⅓, unless the recipe has them as fractions.
      const decimal = /^\s*(?:kg|kilo|l\b|lit)/i.test(after) && !/[/½¼¾⅓⅔⅛⅜⅝⅞]/.test(whole)
      const scaled = (s: string) => {
        const n = parseAmount(s) * factor
        return decimal ? String(+n.toFixed(2)) : formatAmount(n, large)
      }
      return b ? `${scaled(a)}${sep}${scaled(b)}` : scaled(a)
    })
    .replace(COUNTED, (_, amount: string, space: string, unit: string) => {
      const n = parseAmount(amount.split(/-|–/).pop()!)
      return `${amount}${space}${unit}${n > 1 ? 's' : ''}`
    })
}

// Units whose plural changes with the amount: "1 cup" doubled is "2 cups".
const COUNTED = new RegExp(
  String.raw`(${NUM}(?:\s*(?:-|–)\s*${NUM})?)(\s+)(cup|tablespoon|teaspoon|clove|can|tin|slice|stick|pound|ounce|pint|quart)s?\b`,
  'g',
)

/** The number of servings a "Serves 4" or "Makes 12 cookies" fact gives, if any. */
export function baseServings(facts: { label: string; value: string }[]): number | null {
  const fact = facts.find((f) => /^(serves|makes)$/i.test(f.label))
  const m = fact?.value.match(/\d+/)
  return m ? +m[0] : null
}
