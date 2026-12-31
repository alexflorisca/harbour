/** Reading a recipe note (see ../backend/recipes.py for the layout it is saved in) back into its parts. */

import { webHref } from '@/lib/html'
import { unfilled } from '@/lib/template'

interface RecipeGroup {
  heading: string
  items: string[]
}

export interface RecipeDoc {
  image: string | null
  facts: { label: string; value: string }[]
  description: string
  ingredients: RecipeGroup[]
  steps: RecipeGroup[]
  notes: string[]
  source: { href: string; label: string; by: string } | null
}

type Section = 'intro' | 'ingredients' | 'steps' | 'notes' | 'other'

function sectionFor(heading: string): Section {
  if (/^ingredients?\b/i.test(heading)) return 'ingredients'
  if (/^(method|instructions|directions|steps|preparation)\b/i.test(heading)) return 'steps'
  if (/^(notes?|tips?)\b/i.test(heading)) return 'notes'
  return 'other'
}

function parseFacts(p: Element): { label: string; value: string }[] {
  const facts: { label: string; value: string }[] = []
  for (const node of Array.from(p.childNodes)) {
    if (node.nodeName === 'STRONG' || node.nodeName === 'B') {
      facts.push({ label: node.textContent?.trim() ?? '', value: '' })
    } else if (facts.length) {
      facts[facts.length - 1].value += node.textContent ?? ''
    }
  }
  return facts
    .map((f) => ({ label: f.label, value: f.value.replace(/·/g, '').trim() }))
    .filter((f) => f.label && f.value && f.value !== '–')
}

/** The recipe's parts, or null when the note no longer has ingredients or steps under their headings. */
export function parseRecipe(html: string): RecipeDoc | null {
  const doc = new DOMParser().parseFromString(html, 'text/html')
  const r: RecipeDoc = { image: null, facts: [], description: '', ingredients: [], steps: [], notes: [], source: null }
  let section: Section = 'intro'

  const addItems = (items: string[]) => {
    const groups = section === 'ingredients' ? r.ingredients : r.steps
    if (!groups.length) groups.push({ heading: '', items: [] })
    groups[groups.length - 1].items.push(...items)
  }

  for (const el of Array.from(doc.body.children)) {
    const text = el.textContent?.replace(/\s+/g, ' ').trim() ?? ''
    const tag = el.tagName
    const img = tag === 'IMG' ? el : el.querySelector('img')
    if (img && !text) {
      r.image ??= img.getAttribute('src')
      continue
    }
    if (tag === 'H1' || tag === 'H2') {
      section = sectionFor(text)
      continue
    }
    if (tag === 'P' && /^From\s/.test(text) && el.querySelector('a')) {
      const a = el.querySelector('a')!
      r.source = { href: webHref(a.getAttribute('href')), label: a.textContent ?? '', by: text.split(', by ')[1] ?? '' }
      continue
    }
    if (section === 'intro') {
      if (tag === 'P' && el.querySelector('strong, b') && !r.facts.length && !r.description) r.facts = parseFacts(el)
      else if (text) r.description = r.description ? `${r.description} ${text}` : text
    } else if (section === 'ingredients' || section === 'steps') {
      if (/^H[3-6]$/.test(tag)) {
        const groups = section === 'ingredients' ? r.ingredients : r.steps
        groups.push({ heading: text.replace(/:$/, ''), items: [] })
      } else if (tag === 'UL' || tag === 'OL') {
        addItems(
          Array.from(el.querySelectorAll(':scope > li'))
            .map((li) => li.textContent?.replace(/\s+/g, ' ').trim() ?? '')
            .filter(Boolean),
        )
      } else if (text) {
        addItems([text])
      }
    } else if (section === 'notes' && text) {
      const lis = Array.from(el.querySelectorAll('li'))
      r.notes.push(...(lis.length ? lis.map((li) => li.textContent?.trim() ?? '').filter(Boolean) : [text]))
    }
  }
  r.ingredients = r.ingredients.filter((g) => g.items.length)
  r.steps = r.steps.filter((g) => g.items.length)
  return r.ingredients.length || r.steps.length ? r : null
}

export const isBlankRecipe = (html: string) => unfilled(html, ['Ingredients', 'Method', 'Notes'])

const QUANTITY = new RegExp(
  String.raw`^((?:about |approx\.? )?(?:\d+(?:[.,/]\d+)?|[½¼¾⅓⅔⅛⅜⅝⅞])(?:\s*(?:-|–|to|and|or|\d+\/\d+|[½¼¾⅓⅔⅛⅜⅝⅞]|\d+))*` +
    String.raw`\s*(?:cups?|tbsps?\.?|tablespoons?|tsps?\.?|teaspoons?|g|grams?|kg|ml|l|litres?|liters?|oz\.?|ounces?|lbs?\.?|pounds?|cloves?|pinch(?:es)?|handfuls?|tins?|cans?|sticks?|slices?|large|medium|small|whole)?)(?=[\s,(/]|$)`,
  'i',
)

/** An ingredient split into its amount and the rest, so the amount can be picked out at a glance. */
export function splitQuantity(line: string): [string, string] {
  const m = line.match(QUANTITY)
  return m ? [m[1], line.slice(m[1].length)] : ['', line]
}
