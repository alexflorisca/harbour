import { format, isToday, isTomorrow, isYesterday, parseISO } from 'date-fns'
import { saysYear } from '@/lib/year'

export const iso = (d: Date) => format(d, 'yyyy-MM-dd')

export function dayLabel(day: string) {
  const d = parseISO(day)
  if (isToday(d)) return 'Today'
  if (isTomorrow(d)) return 'Tomorrow'
  if (isYesterday(d)) return 'Yesterday'
  return format(d, saysYear(d) ? 'd MMM yyyy' : 'EEE d MMM')
}

export const EVERY_LABEL = { week: 'Weekly', fortnight: 'Every two weeks', month: 'Monthly', year: 'Yearly' } as const


/** Shouty bank text as people write it: "TESCO STORES" becomes "Tesco Stores". Mixed case is left alone. */
// Names people write in capitals. Other short words ("TAX", "TO", "LTD") read better in ordinary case.
const INITIALS = new Set(['ee', 'bt', 'o2', 'uk', 'tfl', 'hmrc', 'dvla', 'nhs', 'aa', 'rac', 'bp', 'hsbc', 'tsb', 'rbs', 'dhl', 'dpd', 'ups', 'tv', 'jd', 'gbk', 'pdsa', 'rspca', 'rspb', 'ymca', 'hp', 'ibm', 'bbc', 'itv', 'dfs', 'atm', 'cex', 'edf', 'sse', 'vat'])

export function tidy(text: string): string {
  if (text !== text.toUpperCase() && text !== text.toLowerCase()) return text
  return text
    .split(' ')
    .map((w) => (INITIALS.has(w.toLowerCase()) ? w.toUpperCase() : w.toLowerCase().replace(/(^|[(/-])(\p{L})/gu, (_, gap: string, ch: string) => gap + ch.toUpperCase())))
    .join(' ')
}

const HIDE_KEY = 'harbour.money.hideAmounts'

/** Whether amounts are blurred, for looking at Money with someone beside you. Kept on this device. */
export const amountsHidden = () => {
  try {
    return localStorage.getItem(HIDE_KEY) === '1'
  } catch {
    return false
  }
}

export const setAmountsHidden = (hidden: boolean) => {
  try {
    if (hidden) localStorage.setItem(HIDE_KEY, '1')
    else localStorage.removeItem(HIDE_KEY)
  } catch {
    /* private mode: the choice lasts until the page closes */
  }
}

/** Blurs every figure inside an element carrying `data-hide-amounts`; figures use `tabular-nums`. */
export const hideAmountsClass = '[&[data-hide-amounts]_.tabular-nums]:blur-[7px] [&_.tabular-nums]:transition-[filter]'

export const PACE: Record<'lower' | 'usual' | 'higher', string> = {
  lower: 'Spending is a little lower than usual by this point in the month.',
  usual: 'Spending is about where it usually is by now.',
  higher: 'Spending is a little ahead of a usual month so far.',
}
