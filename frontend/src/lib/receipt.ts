/** Reading a receipt note (see backend/app/receipts.py for the layout it is saved in) back into its parts. */

import { webHref } from './html'
import { unfilled } from './template'

export interface ReceiptDoc {
  shop: string
  date: string
  total: string
  lines: { what: string; price: string }[]
  order: string
  paidWith: string
  /** ISO dates, or '' when not known. */
  returnBy: string
  warrantyUntil: string
  notes: string[]
  source: { href: string; label: string } | null
}

const blank = (v: string) => (v.trim() === '–' ? '' : v.trim())

/** The receipt's parts, or null when the note no longer has its Items and Details headings. */
export function parseReceipt(html: string): ReceiptDoc | null {
  const doc = new DOMParser().parseFromString(html, 'text/html')
  const r: ReceiptDoc = {
    shop: '',
    date: '',
    total: '',
    lines: [],
    order: '',
    paidWith: '',
    returnBy: '',
    warrantyUntil: '',
    notes: [],
    source: null,
  }
  let section = ''
  let seen = 0
  for (const el of Array.from(doc.body.children)) {
    const text = el.textContent?.replace(/\s+/g, ' ').trim() ?? ''
    if (el.tagName === 'H2') {
      section = text.toLowerCase()
      if (section === 'items' || section === 'details') seen += 1
      continue
    }
    if (el.tagName === 'P' && /^From\s/.test(text) && el.querySelector('a')) {
      const a = el.querySelector('a')!
      r.source = { href: webHref(a.getAttribute('href')), label: a.textContent ?? '' }
      continue
    }
    if (!section && el.tagName === 'P' && el.querySelector('strong')) {
      for (const strong of Array.from(el.querySelectorAll('strong'))) {
        let value = ''
        for (let n = strong.nextSibling; n && n.nodeName !== 'STRONG'; n = n.nextSibling) value += n.textContent ?? ''
        value = blank(value.replace(/·/g, ''))
        const label = strong.textContent?.trim().toLowerCase()
        if (label === 'shop') r.shop = value
        else if (label === 'date') r.date = value
        else if (label === 'total') r.total = value
      }
      continue
    }
    const lis = Array.from(el.querySelectorAll('li')).map((li) => li)
    if (section === 'items') {
      for (const li of lis) {
        const line = li.textContent?.trim() ?? ''
        if (!line) continue
        const at = line.lastIndexOf(' — ')
        r.lines.push(at > 0 ? { what: line.slice(0, at), price: line.slice(at + 3) } : { what: line, price: '' })
      }
    } else if (section === 'details') {
      for (const li of lis) {
        const label = li.querySelector('strong')?.textContent?.trim() ?? ''
        const value = blank((li.textContent ?? '').slice(label.length))
        const key = label.toLowerCase()
        if (key === 'order') r.order = value
        else if (key === 'paid with') r.paidWith = value
        else if (key === 'return by') r.returnBy = value
        else if (key === 'warranty until') r.warrantyUntil = value
      }
    } else if (section === 'notes' && text) {
      r.notes.push(text)
    }
  }
  return seen === 2 ? r : null
}

export const RECEIPT_TEMPLATE = {
  tag: 'receipt',
  isBlank: (html: string) => unfilled(html, ['Items', 'Details', 'Notes']),
}
