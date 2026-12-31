import { differenceInCalendarDays, format, isValid, parse, parseISO } from 'date-fns'
import { type ReceiptIn } from '../../api'
import type { ReceiptDoc } from '../../lib/receipt'

export function when(iso: string): Date | null {
  const d = parseISO(iso)
  return isValid(d) ? d : null
}

/** How long is left until a date: "12 days left", "5 months left", or "Passed". */
export function howLong(iso: string): string {
  const d = when(iso)
  if (!d) return ''
  const left = differenceInCalendarDays(d, new Date())
  if (left < 0) return 'Passed'
  if (left === 0) return 'Today'
  if (left <= 60) return `${left} ${left === 1 ? 'day' : 'days'} left`
  return `${Math.round(left / 30.4)} months left`
}

/** The purchase date as an ISO date. The layout writes it as "3 Dec 2024"; older notes may hold an ISO date. */
function isoDay(text: string): string {
  for (const d of [parse(text, 'd MMM yyyy', new Date()), parseISO(text)]) if (isValid(d)) return format(d, 'yyyy-MM-dd')
  return ''
}

export function draftOf(r: ReceiptDoc): ReceiptIn {
  return {
    shop: r.shop,
    date: isoDay(r.date),
    total: r.total,
    lines: r.lines.map((l) => ({ ...l })),
    order: r.order,
    paid_with: r.paidWith,
    return_by: when(r.returnBy) ? r.returnBy : '',
    warranty_until: when(r.warrantyUntil) ? r.warrantyUntil : '',
    notes: r.notes,
  }
}
