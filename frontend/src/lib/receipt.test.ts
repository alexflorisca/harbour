// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest'
import { parseReceipt } from './receipt'

const NOTE =
  '<p><strong>Shop</strong> Argos · <strong>Date</strong> 1 Dec 2026 · <strong>Total</strong> £43.94</p>' +
  '<h2>Items</h2><ul><li><p>Bosch 1.7L Kettle — £39.99</p></li><li><p>Delivery — £3.95</p></li></ul>' +
  '<h2>Details</h2><ul><li><p><strong>Order</strong> AB-1</p></li><li><p><strong>Paid with</strong> Visa</p></li>' +
  '<li><p><strong>Return by</strong> 2026-12-31</p></li><li><p><strong>Warranty until</strong> –</p></li></ul>' +
  '<h2>Notes</h2><p>Gift for Sam</p><p>From <a href="https://mail.google.com/x">Gmail</a></p>'

describe('parseReceipt', () => {
  it('reads the layout the server saves', () => {
    expect(parseReceipt(NOTE)).toEqual({
      shop: 'Argos',
      date: '1 Dec 2026',
      total: '£43.94',
      lines: [
        { what: 'Bosch 1.7L Kettle', price: '£39.99' },
        { what: 'Delivery', price: '£3.95' },
      ],
      order: 'AB-1',
      paidWith: 'Visa',
      returnBy: '2026-12-31',
      warrantyUntil: '',
      notes: ['Gift for Sam'],
      source: { href: 'https://mail.google.com/x', label: 'Gmail' },
    })
  })

  it('gives up when the headings are gone', () => {
    expect(parseReceipt('<p>Just a note about a kettle</p>')).toBeNull()
  })
})
