/** Quick-add parsing for tasks, matching backend/app/tasks.py: "call the plumber tomorrow #home" is due tomorrow on
 * the home list. Runs as you type, so the input can show what it found. */

// prettier-ignore
const WEEKDAYS: Record<string, number> = {
  mon: 0, monday: 0, tue: 1, tues: 1, tuesday: 1, wed: 2, weds: 2, wednesday: 2, thu: 3, thur: 3, thurs: 3, thursday: 3,
  fri: 4, friday: 4, sat: 5, saturday: 5, sun: 6, sunday: 6,
}
// prettier-ignore
const MONTHS: Record<string, number> = {
  jan: 1, january: 1, feb: 2, february: 2, mar: 3, march: 3, apr: 4, april: 4, may: 5, jun: 6, june: 6, jul: 7, july: 7,
  aug: 8, august: 8, sep: 9, sept: 9, september: 9, oct: 10, october: 10, nov: 11, november: 11, dec: 12, december: 12,
}
const NUMBERS: Record<string, number> = { a: 1, an: 1, one: 1, two: 2, three: 3 }
const alt = (o: Record<string, number>) =>
  Object.keys(o)
    .sort((a, b) => b.length - a.length)
    .join('|')
const WD = alt(WEEKDAYS)
// Short forms that are also everyday words ("sun cream", "sat nav") only count as days after on/by/due/for/this.
const WD_BARE = alt(Object.fromEntries(Object.entries(WEEKDAYS).filter(([w]) => !['sun', 'sat', 'wed'].includes(w))))
const MON = alt(MONTHS)
const ORD = String.raw`(\d{1,2})(?:st|nd|rd|th)?`
const LEAD = String.raw`(?:(?:on|by|due|for)\s+)?`
// A part of the day said after a date ("monday morning"), taken out with it. It settles whether "at 8" is the
// morning or the evening, and is never a time itself.
const PART = String.raw`(?:\s+(?:morning|afternoon|evening|night))?`

const PATTERNS: [string, string][] = [
  ['iso', String.raw`${LEAD}(\d{4})-(\d{2})-(\d{2})`],
  ['today', String.raw`${LEAD}(today|tonight|this (?:morning|afternoon|evening))`],
  ['day_after', String.raw`${LEAD}(?:the\s+)?day\s+after\s+(?:tomorrow|tmrw|tmr)${PART}`],
  ['tomorrow', String.raw`${LEAD}(tomorrow|tmrw|tmr)${PART}`],
  ['in', String.raw`in\s+(\d{1,3}|a|an|one|two|three)\s+(day|days|week|weeks|fortnight|fortnights|month|months)`],
  ['month_end', String.raw`${LEAD}(?:the\s+)?end\s+of\s+(?:the\s+)?(month|year)|(eom|eoy)`],
  ['next_week', String.raw`${LEAD}next\s+week`],
  ['next_month', String.raw`${LEAD}next\s+month`],
  ['next_weekend', String.raw`${LEAD}next\s+weekend`],
  ['weekend', String.raw`${LEAD}(?:this\s+)?weekend`],
  // "sat 2 jan" is the date; the day's name only goes with it.
  ['day_month', String.raw`${LEAD}(?:${WD}),?\s+(?:the\s+)?${ORD}\s+(?:of\s+)?(${MON})(?:\s+(\d{4}))?`],
  ['month_day', String.raw`${LEAD}(?:${WD}),?\s+(${MON})\s+${ORD}(?:,?\s+(\d{4}))?`],
  ['slash', String.raw`${LEAD}(?:${WD}),?\s+(\d{1,2})\/(\d{1,2})(?:\/(\d{2,4}))?`],
  ['next_wd', String.raw`${LEAD}next\s+(${WD})${PART}`],
  ['wd', String.raw`(?:on|by|due|for|this)\s+(${WD})${PART}`],
  ['wd', String.raw`(${WD_BARE})${PART}`],
  ['day_month', String.raw`${LEAD}${ORD}\s+(?:of\s+)?(${MON})(?:\s+(\d{4}))?`],
  ['month_day', String.raw`${LEAD}(${MON})\s+${ORD}(?:,?\s+(\d{4}))?`],
  ['slash', String.raw`${LEAD}(\d{1,2})\/(\d{1,2})(?:\/(\d{2,4}))?`],
]
const UNITS: Record<string, string> = { day: 'd', week: 'w', month: 'm', year: 'y' }
// Code null means it depends on the match; see repeatOf.
const REPEATS: [string, string | null][] = [
  [String.raw`every\s+week\s*day|every\s+work\s*day|weekdays|every\s+mon(?:day)?\s*(?:to|-|–)\s*fri(?:day)?`, 'wd'],
  [String.raw`every\s+day|daily`, '1d'],
  [String.raw`every\s+([1-9]\d{0,2})\s+(day|week|month|year)s?`, null],
  [String.raw`every\s+other\s+(day|week|month|year)`, null],
  [String.raw`every\s+other\s+(${WD})`, '2w-day'],
  [String.raw`(?:on\s+)?the\s+${ORD}\s+(?:day\s+)?of\s+(?:every|each)\s+month`, '1m-day'],
  [String.raw`(?:every|each)\s+month\s+on\s+the\s+${ORD}|monthly\s+on\s+the\s+${ORD}`, '1m-day'],
  [String.raw`every\s+fortnight|fortnightly`, '2w'],
  [String.raw`every\s+week|weekly`, '1w'],
  [String.raw`every\s+month|monthly`, '1m'],
  [String.raw`every\s+year|yearly|annually`, '1y'],
  [String.raw`every\s+(${WD})${PART}`, null],
]
const REPEATS_COMPILED = REPEATS.map(([p, code]) => [new RegExp(String.raw`(?<![\w#/-])(?:${p})(?![\w/-])`, 'i'), code] as const)
const COMPILED = PATTERNS.map(([name, p]) => [name, new RegExp(String.raw`(?<![\w#/-])${p}(?![\w/-])`, 'i')] as const)
const LIST_RE = /(?<!\S)#(\p{L}[\p{L}\p{N}_-]*)/u

// prettier-ignore
const HOURS: Record<string, number> = {
  one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12,
}
const HOUR = String.raw`(\d{1,2}|${Object.keys(HOURS).join('|')})`
const HALF = String.raw`([ap])\.?m\.?`
/** The end of "3pm to 4pm", which a task has no use for. */
const UNTIL = String.raw`(?:\s*(?:-|–|to|until)\s*\d{1,2}(?:[:.]\d{2})?\s*[ap]\.?m\.?)?`
/** Ways of saying a time, tried in order. Each names what its groups are; see findTime. */
const TIMES = [
  ['soon', String.raw`in\s+(?:half\s+an\s+hour|(\d{1,3}|a|an|one|two|three)\s+(minutes?|mins?|hours?|hrs?))`],
  ['past', String.raw`(?:(?:at|by)\s+)?(half|quarter)\s+(past|to)\s+${HOUR}(?:\s*${HALF})?`],
  ['noon', String.raw`(?:at|by)\s+(?:noon|midday)`],
  ['half', String.raw`(?:(?:at|by|from|for|@)\s*)?(\d{1,2})(?:[:.](\d{2}))?\s*${HALF}${UNTIL}`],
  ['clock', String.raw`(?:at|by|from|@)\s*(\d{1,2}):(\d{2})`],
  // Without "at" it could be a score or a verse, so it has to be beside a date: "tomorrow 15:00".
  ['beside', String.raw`(\d{1,2}):(\d{2})`],
  ['hour', String.raw`(?:at|@)\s*${HOUR}(\s*o['’]?clock|\s+in\s+the\s+(?:morning|afternoon|evening)|\s+at\s+night)?`],
].map(([kind, p]) => [kind, new RegExp(String.raw`(?<![\w#/:.£$€-])(?:${p})(?![\w/-]|[:.]\d|\s*[-–]\s*\d)`, 'gi')] as const)
/** What can follow "at 7" for it to be a time: "dinner at 7 with Sam", but not "look at 7 houses". */
const GOES_ON = /^\s+(?:with|about|for|to|and)\s+\D/i

const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate())
const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)
/** Monday is 0, as in Python. */
const weekday = (d: Date) => (d.getDay() + 6) % 7

function make(y: number, m: number, d: number): Date | null {
  const date = new Date(y, m - 1, d)
  return date.getFullYear() === y && date.getMonth() === m - 1 && date.getDate() === d ? date : null
}

function future(d: number, m: number, year: number | null, today: Date): Date | null {
  const date = make(year ?? today.getFullYear(), m, d)
  if (date && year === null && date < today) return make(today.getFullYear() + 1, m, d)
  return date
}

function resolve(name: string, g: string[], today: Date): Date | null {
  switch (name) {
    case 'iso':
      return make(+g[0], +g[1], +g[2])
    case 'today':
      return today
    case 'tomorrow':
      return addDays(today, 1)
    case 'day_after':
      return addDays(today, 2)
    case 'in': {
      const n = /^\d+$/.test(g[0]) ? +g[0] : NUMBERS[g[0].toLowerCase()]
      const unit = g[1].toLowerCase()
      if (unit.startsWith('day')) return addDays(today, n)
      if (unit.startsWith('week')) return addDays(today, 7 * n)
      if (unit.startsWith('fortnight')) return addDays(today, 14 * n)
      const total = today.getMonth() + n
      const y = today.getFullYear() + Math.floor(total / 12)
      for (const d of [today.getDate(), 30, 29, 28]) {
        const date = make(y, (total % 12) + 1, d)
        if (date) return date
      }
      return null
    }
    case 'month_end':
      if ((g[0] || g[1]).toLowerCase().endsWith('y')) return new Date(today.getFullYear(), 11, 31)
      return new Date(today.getFullYear(), today.getMonth() + 1, 0)
    case 'next_week':
      return addDays(today, 7 - weekday(today))
    case 'next_month':
      return new Date(today.getFullYear(), today.getMonth() + 1, 1)
    case 'next_weekend':
      // The Saturday after this weekend's; said on a Sunday, the coming Saturday.
      return addDays(today, ((5 - weekday(today) + 7) % 7 || 7) + (weekday(today) < 5 ? 7 : 0))
    case 'weekend':
      return weekday(today) === 6 ? today : addDays(today, (5 - weekday(today) + 7) % 7)
    case 'wd':
      return addDays(today, (WEEKDAYS[g[0].toLowerCase()] - weekday(today) + 7) % 7 || 7)
    case 'next_wd':
      return addDays(today, 7 - weekday(today) + WEEKDAYS[g[0].toLowerCase()])
    case 'day_month':
      return future(+g[0], MONTHS[g[1].toLowerCase()], g[2] ? +g[2] : null, today)
    case 'month_day':
      return future(+g[1], MONTHS[g[0].toLowerCase()], g[2] ? +g[2] : null, today)
    case 'slash': {
      let y = g[2] ? +g[2] : null
      if (y !== null && y < 100) y += 2000
      return future(+g[0], +g[1], y, today)
    }
  }
  return null
}

/** "every monday and wednesday", "sat or sun": more than one date or repeat can say. The words stay in the task, which is
 * for the first of those days. */
const SEVERAL = new RegExp(
  String.raw`(?<![\w#/-])(every\s+)?(?:${WD})(?:\s*(?:,|&|\band\b|\bor\b)\s*(?:and\s+|or\s+)?(?:${WD}))+(?![\w/-])`,
  'i',
)

/** The first of several weekdays, today included for "every". */
function firstOf(m: RegExpExecArray, today: Date): Date {
  const named = m[0].match(new RegExp(String.raw`\b(?:${WD})\b`, 'gi'))!
  return addDays(today, Math.min(...named.map((w) => (WEEKDAYS[w.toLowerCase()] - weekday(today) + 7) % 7 || (m[1] ? 0 : 7))))
}

function repeatOf(code: string | null, g: string[], today: Date): [string, Date | null] {
  if (code === '1m-day') {
    // The next time that day of the month comes round, today included; the last day of a shorter month.
    const wanted = +g.find(Boolean)!
    for (let ahead = 0; ; ahead++) {
      const last = new Date(today.getFullYear(), today.getMonth() + ahead + 1, 0)
      const first = new Date(last.getFullYear(), last.getMonth(), Math.min(wanted, last.getDate()))
      if (first >= today) return ['1m', first]
    }
  }
  if (code === '2w-day') return ['2w', addDays(today, (WEEKDAYS[g[0].toLowerCase()] - weekday(today) + 7) % 7)]
  // Weekdays start on the coming weekday, not a Saturday.
  if (code === 'wd') return ['wd', addDays(today, weekday(today) > 4 ? 7 - weekday(today) : 0)]
  if (code) return [code, null]
  if (/^\d+$/.test(g[0])) return [`${+g[0]}${UNITS[g[1].toLowerCase()]}`, null]
  if (UNITS[g[0].toLowerCase()]) return [`2${UNITS[g[0].toLowerCase()]}`, null]
  return ['1w', addDays(today, (WEEKDAYS[g[0].toLowerCase()] - weekday(today) + 7) % 7)]
}

/** The hour of the day. With no am or pm, 1 to 7 is the afternoon unless the morning is mentioned, and the evening makes
 * any hour a late one. "07:30" is how a 24-hour clock writes it, so it's taken as it is. */
function hourOf(hour: string, half: string | undefined, said: string): number | null {
  const h = HOURS[hour.toLowerCase()] ?? +hour
  if (h > 23 || (half && (h < 1 || h > 12))) return null
  if (half) return (h % 12) + (half.toLowerCase() === 'p' ? 12 : 0)
  if (hour.startsWith('0')) return h
  if (/\b(?:evening|night|tonight)\b/i.test(said)) return h < 12 ? h + 12 : h
  return h >= 1 && h <= 7 && !/\bmorning\b/i.test(said) ? h + 12 : h
}

const clock = (h: number, m: number) => `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`

/** The time in `text`, which is `said` with the date, repeat and list (at `spans`) blanked out, and where it is. A
 * moment for "in 20 minutes" also says the day. */
function findTime(
  text: string,
  said: string,
  spans: [number, number][],
  now: Date,
): { time: string; on?: Date; span: [number, number] } | null {
  const beside = (at: number, step: number) => {
    while (at >= 0 && at < said.length && /\s/.test(said[at])) at += step
    return spans.some(([start, end]) => at >= start && at < end)
  }
  for (const [kind, rx] of TIMES) {
    for (const m of text.matchAll(rx)) {
      const g = m.slice(1)
      const start = m.index!
      const end = start + m[0].length
      if (kind === 'soon') {
        const n = !g[0] ? 30 : (/^\d+$/.test(g[0]) ? +g[0] : NUMBERS[g[0].toLowerCase()]) * (/^h/i.test(g[1]) ? 60 : 1)
        // On the minute, so it's never a little early.
        const at = new Date(now.getTime() + n * 60_000 + 59_000)
        return { time: clock(at.getHours(), at.getMinutes()), on: day(at), span: [start, end] }
      }
      let h: number | null
      let minute = 0
      if (kind === 'noon') h = 12
      else if (kind === 'past') {
        h = hourOf(g[2], g[3], said)
        if (h !== null) {
          const past = h * 60 + (g[0].toLowerCase() === 'half' ? 30 : 15) * (g[1].toLowerCase() === 'past' ? 1 : -1)
          h = Math.floor(past / 60 + 24) % 24
          minute = (past + 1440) % 60
        }
      } else if (kind === 'hour') {
        const rest = text.slice(end)
        if (!(g[1] || /^[\s.,;!]*$/.test(rest) || beside(end, 1) || GOES_ON.test(rest))) continue
        h = hourOf(g[0], undefined, said)
      } else {
        if (kind === 'beside' && !(beside(start - 1, -1) || beside(end, 1))) continue
        h = hourOf(g[0], kind === 'half' ? g[2] : undefined, said)
        minute = +(g[1] ?? 0)
      }
      if (h !== null && minute < 60) return { time: clock(h, minute), span: [start, end] }
    }
  }
  return null
}

const isoDate = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

interface Parsed {
  text: string
  due: string | null
  /** "HH:MM", always with a date. */
  time: string | null
  /** "wd" for weekdays, else a count and d, w, m or y: "2w" is fortnightly. */
  repeat: string | null
  list: string | null
  /** Where the date phrase, time, repeat and #list were in the input, for highlighting. */
  dateSpan: [number, number] | null
  timeSpan: [number, number] | null
  repeatSpan: [number, number] | null
  listSpan: [number, number] | null
  /** 1 is highest, 3 lowest, 0 none: "!1" or "p1". */
  priority: number
  prioritySpan: [number, number] | null
}

const PRIORITY_RE = /(?<!\S)(?:!|p)([1-3])(?!\S)/i

// Matching backend/app/shopping_words.py.
const SHOPPING = String.raw`(?:(?:food |grocery )?shopping|grocer(?:y|ies))`
/** "shopping-onions", "shopping list: onions, milk" */
export const JOTTED = new RegExp(
  String.raw`^\s*${SHOPPING}(?:[ -]list)?\s*[-–:]\s*(?!(?:list|shopping|cent(?:re|er)|trip|bags?)\b)(?=\S)`,
  'i',
)
/** The end of "add onions to the shopping list". */
const ONTO = new RegExp(String.raw`(?<!\s)\s+(?:to|on(?:to)?)\s+(?:(?:the|my|our)\s+)?${SHOPPING}(?:\s+list)?(?:\s+please)?[\s.!?]*$`, 'i')
const ADDING = /^\s*(?:please\s+)?(?:add|put|stick|pop)\s+(?=\S)/i

/** Where words say that the rest is for the shopping list, and any "add" before it. */
function findShopping(input: string): { span: [number, number]; lead: [number, number] | null } | null {
  const jotted = JOTTED.exec(input)
  if (jotted) return { span: [0, jotted[0].length], lead: null }
  const lead = ADDING.exec(input)
  const onto = lead && ONTO.exec(input)
  return onto ? { span: [onto.index, input.length], lead: [0, lead[0].length] } : null
}

/** The things in "milk, fish and chips, eggs". Only commas part them: "and" is often in a name. */
export const thingsIn = (text: string) =>
  text
    .split(/\s*,\s*(?:and\s+)?/i)
    .map((t) => t.trim())
    .filter(Boolean)

/** The #list in the input and where it is. A list that already exists can have spaces in its name ("#home
 * improvements"), so after a # the longest such name wins; otherwise a list is one word, with - for spaces. */
function findList(input: string, known: string[] = []): { name: string; span: [number, number] } | null {
  const names = [...known].sort((a, b) => b.length - a.length)
  for (const m of input.matchAll(/(?<!\S)#/g)) {
    const at = m.index! + 1
    const after = input.slice(at)
    for (const name of names) {
      for (const form of new Set([name, name.replace(/ /g, '-')])) {
        const next = after.charAt(form.length)
        if (after.slice(0, form.length).toLowerCase() === form.toLowerCase() && !/[\p{L}\p{N}_-]/u.test(next)) {
          return { name, span: [m.index!, at + form.length] }
        }
      }
    }
  }
  const m = LIST_RE.exec(input)
  return m ? { name: m[1].replace(/-/g, ' '), span: [m.index, m.index + m[0].length] } : null
}

const blank = (s: string, span: [number, number] | null) =>
  span ? s.slice(0, span[0]) + ' '.repeat(span[1] - span[0]) + s.slice(span[1]) : s

export function parseTask(
  input: string,
  now = new Date(),
  { dates = true, lists = true, priorities = true, known = [] as string[], shopping = 'Shopping' } = {},
): Parsed {
  const today = day(now)
  // The list comes out first, so a list called "next week" isn't read as a date.
  // `shopping` is what the shopping list is called here.
  const toBuy = lists ? findShopping(input) : null
  const found = toBuy ? { name: shopping, span: toBuy.span } : lists ? findList(input, known) : null
  const list = found?.name ?? null
  const listSpan = found?.span ?? null
  const unlisted = blank(blank(input, listSpan), toBuy?.lead ?? null)
  let due: string | null = null
  let dateSpan: [number, number] | null = null
  let repeat: string | null = null
  let repeatSpan: [number, number] | null = null
  let first: Date | null = null
  if (dates) {
    const several = SEVERAL.exec(unlisted)
    const said = several ? unlisted.replace(several[0], '\0'.repeat(several[0].length)) : unlisted
    for (const [rx, code] of REPEATS_COMPILED) {
      const m = rx.exec(said)
      if (m) {
        ;[repeat, first] = repeatOf(code, m.slice(1), today)
        repeatSpan = [m.index, m.index + m[0].length]
        break
      }
    }
    // Dates are looked for with the repeat phrase blanked out, so positions still line up with the input.
    const rest = blank(said, repeatSpan)
    for (const [name, rx] of COMPILED) {
      const m = rx.exec(rest)
      const d = m && resolve(name, m.slice(1), today)
      if (m && d) {
        due = isoDate(d)
        dateSpan = [m.index, m.index + m[0].length]
        break
      }
    }
    if (several) due ??= isoDate(firstOf(several, today))
    if (repeat && !due) due = isoDate(first ?? today)
  }
  let priority = 0
  let prioritySpan: [number, number] | null = null
  const pm = priorities ? PRIORITY_RE.exec(unlisted) : null
  if (pm) {
    priority = Number(pm[1])
    prioritySpan = [pm.index, pm.index + pm[0].length]
  }
  let time: string | null = null
  let timeSpan: [number, number] | null = null
  const spans = [listSpan, repeatSpan, dateSpan, prioritySpan].filter((s) => s !== null)
  const timed = dates ? findTime(spans.reduce(blank, input), input, spans, now) : null
  if (timed) {
    time = timed.time
    timeSpan = timed.span
    if (timed.on) due = isoDate(timed.on)
    // Said without a day it's the next time the clock says it.
    due ??= isoDate(time > clock(now.getHours(), now.getMinutes()) ? today : addDays(today, 1))
  }
  let text = input
  for (const span of [toBuy?.lead ?? null, timeSpan, dateSpan, repeatSpan, listSpan, prioritySpan].filter(Boolean).sort((a, b) => b![0] - a![0]) as [number, number][]) {
    text = text.slice(0, span[0]) + text.slice(span[1])
  }
  text = text
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/^[\s,;:-]+|[\s,;-]+$/g, '')
  return { text, due, time, repeat, list, dateSpan, timeSpan, repeatSpan, listSpan, priority, prioritySpan }
}

/** While a #list is being typed at `caret`: the lists that fit what's typed so far, where the # word is, and whether
 * it already names a list. Null when the caret isn't in one. */
export function listSuggestions(
  input: string,
  caret: number,
  lists: string[],
  max = 6,
): { start: number; end: number; typed: string; names: string[]; exact: boolean } | null {
  const before = input.slice(0, caret)
  const start = before.search(/(?<!\S)#[^#]*$/)
  if (start < 0) return null
  const typed = before.slice(start + 1)
  const words = typed.toLowerCase().replace(/-/g, ' ')
  if (/^\s/.test(typed) || /\s{2}/.test(typed)) return null
  // A whole list name and then a space: that's the list chosen.
  if (/\s$/.test(typed) && lists.some((l) => l.toLowerCase() === words.trim())) return null
  const names = lists.filter((l) => l.toLowerCase().startsWith(words) && l.toLowerCase() !== words)
  const exact = lists.some((l) => l.toLowerCase() === words)
  // Past a space, it's only a list name while it still fits one; otherwise it's the rest of the task.
  if (/\s/.test(typed) && !names.length) return null
  if ((!typed || exact) && !names.length) return null
  // The # word runs on past the caret to the next space, so picking a list replaces all of it.
  const rest = input.slice(caret).match(/^[^\s#]*/)![0]
  return { start, end: caret + rest.length, typed, names: names.slice(0, max), exact }
}
