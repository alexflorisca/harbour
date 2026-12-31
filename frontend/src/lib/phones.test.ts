// @vitest-environment happy-dom
import { beforeAll, expect, it, vi } from 'vitest'

// Example numbers only: 020 7946 0xxx is kept for made-up numbers, and 07400 123456 is libphonenumber's own example.
let phones: typeof import('./phones')
beforeAll(async () => {
  vi.stubGlobal('navigator', { ...navigator, languages: ['en-US', 'en'] })
  vi.spyOn(Intl.DateTimeFormat.prototype, 'resolvedOptions').mockReturnValue({
    timeZone: 'Europe/London',
  } as Intl.ResolvedDateTimeFormatOptions)
  phones = await import('./phones')
  phones.phoneHref('1')
  vi.restoreAllMocks()
})

const hrefs = (text: string) => phones.phoneParts(text).flatMap((p) => (typeof p === 'string' ? [] : p.href))

it.each([
  ['Call 020 7946 0123 now', 'tel:+442079460123'],
  ['(020) 7946 0123', 'tel:+442079460123'],
  ['02079460123', 'tel:+442079460123'],
  ['+44 (0)20 7946 0123.', 'tel:+442079460123'],
  ['0044 20 7946 0123', 'tel:+442079460123'],
  ['Mobile:07400123456', 'tel:+447400123456'],
  ['Freephone 0800 001066', 'tel:+44800001066'],
  ['Paris: +33 6 12 34 56 78', 'tel:+33612345678'],
  ['020 7946 0123 ext 45', 'tel:+442079460123,45'],
  ['Open 8:00 - 18:00, 020 7946 0123', 'tel:+442079460123'],
  ['Suite 100\n020 7946 0123\n24 Dec', 'tel:+442079460123'],
  ['06.12.34.56.78 is not British but +33.6.12.34.56.78 is French', 'tel:+33612345678'],
  ['16/11/2026 020 7946 0123', 'tel:+442079460123'],
])('finds the number in “%s”', (text, href) => {
  expect(hrefs(text)).toEqual([href])
})

it.each([
  'ref 10203-0045 / 23',
  'Card 4929 1234 5678 9012',
  'Sort code 20-00-00, account 12345678',
  'NHS 943 476 5919',
  'Order 12345 67890',
  'Order 2124567890',
  'GB29 NWBK 6016 1331 9268 19',
  'ISBN 978-0-306-40615-7',
  '24/12/2026 16:26',
  '2026-12-24 08:00 to 2026-12-28 09:30',
  'JD0002207946012345',
  '£1,200.00 of £10,450.00',
  'https://example.com/02079460123',
  'www.example.com/020-7946-0123',
  '02079460123@example.com',
])('leaves “%s” alone', (text) => {
  expect(phones.phoneParts(text)).toEqual([text])
})

it('keeps every word around the numbers', () => {
  const text = 'Sam: 020 7946 0123 or 07400 123456.\nThen lunch'
  const parts = phones.phoneParts(text)
  expect(parts.map((p) => (typeof p === 'string' ? p : p.text)).join('')).toBe(text)
  expect(hrefs(text)).toEqual(['tel:+442079460123', 'tel:+447400123456'])
})

it('reads numbers as they are written where the person is, and in the countries whose languages they read', () => {
  expect(phones.countriesOf('Europe/London', ['en-US'])).toEqual(['GB'])
  expect(phones.countriesOf('Europe/Madrid', ['en-GB', 'en'])).toEqual(['ES', 'GB'])
  expect(phones.countriesOf('America/New_York', ['en-US'])).toEqual(['US'])
  expect(phones.countriesOf('Etc/UTC', ['en-US'])).toEqual(['US'])
})

it('calls a contact’s number even when it isn’t one the rules know', () => {
  expect(phones.phoneHref('(020) 7946-0123')).toBe('tel:+442079460123')
  expect(phones.phoneHref('*123# (voicemail)')).toBe('tel:*123#')
  expect(phones.phoneHref('159')).toBe('tel:159')
})

it('makes links in a drawn page, leaving links it already has', () => {
  const page = document.createElement('div')
  page.innerHTML = '<p>Ring <b>020 7946 0123</b>, or <a href="https://example.com">020 7946 0999</a></p>'
  phones.linkPhones(page, 'color: inherit')
  expect([...page.querySelectorAll('a')].map((a) => a.getAttribute('href'))).toEqual(['tel:+442079460123', 'https://example.com'])
  expect(page.textContent).toBe('Ring 020 7946 0123, or 020 7946 0999')
})
