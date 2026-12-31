/** Money as people say it: "£1,234", or to the penny with `exact`, for a single payment or balance: "£1,234.00". */
export function money(pence: number, currency = 'GBP', exact = false): string {
  return new Intl.NumberFormat('en-GB', {
    style: 'currency',
    currency,
    minimumFractionDigits: exact ? 2 : 0,
    maximumFractionDigits: exact ? 2 : 0,
  }).format(pence / 100)
}

/** The currency's own sign: "£", "€", or its letters where it has none. */
export const symbol = (currency = 'GBP') =>
  new Intl.NumberFormat('en-GB', { style: 'currency', currency, currencyDisplay: 'narrowSymbol' })
    .formatToParts(0)
    .find((p) => p.type === 'currency')?.value ?? currency

/** Pence from what someone typed: "12", "12.5", "£1,200.00". Null for anything else. */
export function parseMoney(text: string): number | null {
  const t = text.replace(/[£$€,\s]/g, '')
  if (!/^-?\d+(\.\d{1,2})?$/.test(t)) return null
  return Math.round(Number(t) * 100)
}

/** The plan's headline in one calm sentence. */
export function headline(left: number, perDay: number, daysLeft: number, currency: string): string {
  if (left <= 0) return left === 0 ? 'Everything this month is spoken for.' : `${money(-left, currency)} over this month’s plan.`
  if (daysLeft <= 1) return 'Left to spend today.'
  return `About ${money(perDay, currency)} a day for the next ${daysLeft} days.`
}
