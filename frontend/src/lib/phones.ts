// Phone numbers written out in text, so that a tap on one calls it wherever it's shown.

import {
  findPhoneNumbersInText,
  getCountries,
  isSupportedCountry,
  parsePhoneNumberFromString,
  type CountryCode,
  type PhoneNumber,
} from 'libphonenumber-js/min'

export interface Phone {
  /** As it was written. */
  text: string
  /** Where a tap goes: the number with its country's code, so it calls the same place from anywhere. */
  href: string
}

/** The country a time zone is in, for zones that are only in one. */
function countryOfZone(zone: string, likely: CountryCode[]): CountryCode | undefined {
  // A method in newer browsers, a property in older ones and missing in some, so TypeScript doesn't know it.
  type WithZones = Intl.Locale & { getTimeZones?: () => string[] | undefined; timeZones?: string[] }
  return [...likely, ...getCountries()].find((c) => {
    const country = new Intl.Locale(`und-${c}`) as WithZones
    return (country.getTimeZones?.() ?? country.timeZones)?.includes(zone)
  })
}

/** The countries a number written without its country's code may be from, likeliest first. */
export function countriesOf(zone: string, languages: readonly string[]): CountryCode[] {
  const spoken = languages.flatMap((l) => new Intl.Locale(l).region ?? []).filter((c): c is CountryCode => isSupportedCountry(c))
  const here = countryOfZone(zone, spoken)
  // American English is what a browser says when nobody has chosen, so it means little anywhere else.
  return [...new Set([...(here ? [here] : []), ...spoken.filter((c) => c !== 'US' || !here)])]
}

let known: CountryCode[] | undefined
const countries = () => (known ??= countriesOf(Intl.DateTimeFormat().resolvedOptions().timeZone, navigator.languages))

// A comma is a pause, after which the phone dials the extension.
const hrefOf = (n: PhoneNumber) => `tel:${n.number}${n.ext ? `,${n.ext}` : ''}`

/** Where a tap on a number that is known to be one goes, such as a contact's. */
export function phoneHref(number: string): string {
  const parsed = parsePhoneNumberFromString(number, countries()[0])
  return parsed?.isValid() ? hrefOf(parsed) : `tel:${number.replace(/[^\d+*#,]/g, '')}`
}

/** Whether a number is written as people write phone numbers, rather than being an order or account number that could be one. */
function writtenAsPhone(text: string, number: PhoneNumber): boolean {
  if (/^[(\s]*(\+|0)/.test(text)) return true
  // Where numbers start with a 0, one without it isn't meant to be called.
  if (/^\(?0/.test(number.formatNational())) return false
  return /\d[^\d]+\d/.test(text)
}

const LONG_ENOUGH = /\d(?:[^\p{L}\d\n]{0,3}\d){6}/u
/** What holds or sits beside digits without being part of a phone number: addresses, dates, times and line ends. */
const NOT_PHONE =
  /(?:https?:\/\/|www\.)\S+|[\w.+-]+@[\w.-]+|(?<!\d[./-]?)\d{1,4}([./-])\d{1,2}\1\d{2,4}(?![./-]?\d)|\d{1,2}:\d{2}|[\n\t|]/gi

/** A text cut into the words around its phone numbers and the numbers themselves. */
export function phoneParts(text: string): (string | Phone)[] {
  if (!LONG_ENOUGH.test(text)) return text ? [text] : []
  // Blotted out at their own length, so what is found stands at the same place in the text.
  const plain = text.replace(NOT_PHONE, (m) => '¦'.repeat(m.length))
  const found: { from: number; to: number; href: string }[] = []
  // With no country known, numbers written with their country's code are still found.
  for (const country of countries().length ? countries() : [undefined]) {
    for (const { startsAt: from, endsAt: to, number } of findPhoneNumbersInText(plain, country)) {
      if (found.some((t) => from < t.to && to > t.from) || !writtenAsPhone(text.slice(from, to), number)) continue
      found.push({ from, to, href: hrefOf(number) })
    }
  }
  const parts: (string | Phone)[] = []
  let at = 0
  for (const { from, to, href } of found.sort((a, b) => a.from - b.from)) {
    if (from > at) parts.push(text.slice(at, from))
    parts.push({ text: text.slice(from, to), href })
    at = to
  }
  if (at < text.length) parts.push(text.slice(at))
  return parts
}

/** The phone numbers in a text, each once. */
export function phonesIn(text: string): Phone[] {
  const found = phoneParts(text).filter((p) => typeof p !== 'string')
  return found.filter((p, i) => found.findIndex((q) => q.href === p.href) === i)
}

/** Makes links of the phone numbers in a page drawn outside React, such as an email. `style` is given to each. */
export function linkPhones(root: Node, style = '') {
  const doc = root.ownerDocument ?? (root as Document)
  const walker = doc.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  const texts: Text[] = []
  while (walker.nextNode()) texts.push(walker.currentNode as Text)
  for (const node of texts) {
    if (node.parentElement?.closest('a, style, script, title')) continue
    const parts = phoneParts(node.data)
    if (parts.every((p) => typeof p === 'string')) continue
    node.replaceWith(
      ...parts.map((p) => {
        if (typeof p === 'string') return p
        const a = doc.createElement('a')
        a.href = p.href
        a.textContent = p.text
        if (style) a.style.cssText = style
        return a
      }),
    )
  }
}
