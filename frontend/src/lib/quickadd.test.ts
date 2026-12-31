import { describe, expect, it } from 'vitest'
import times from '../../../backend/tests/quickadd_times.json'
import shopping from '../../../backend/tests/quickadd_shopping.json'
import { listSuggestions, parseTask, thingsIn } from './quickadd'

const WED = new Date(2026, 11, 2) // a Wednesday

describe('parseTask', () => {
  it.each([
    ['call the plumber tomorrow', 'call the plumber', '2026-12-03'],
    ['buy milk today', 'buy milk', '2026-12-02'],
    ['pay rent on friday', 'pay rent', '2026-12-04'],
    ['dentist wednesday', 'dentist', '2026-12-09'],
    ['book flights next tue', 'book flights', '2026-12-08'],
    ['renew passport in 2 weeks', 'renew passport', '2026-12-16'],
    ['tax return by 31 jan', 'tax return', '2027-01-31'],
    ["mum's birthday dec 14th", "mum's birthday", '2026-12-14'],
    ['bins 5/12', 'bins', '2026-12-05'],
    ['plan holiday next week', 'plan holiday', '2026-12-07'],
    ['clean gutters this weekend', 'clean gutters', '2026-12-05'],
    ['report due 2027-03-01', 'report', '2027-03-01'],
    ['renew passport end of month', 'renew passport', '2026-12-31'],
    ['file accounts by the end of the year', 'file accounts', '2026-12-31'],
    ['end of season sale', 'end of season sale', null],
    ['call the bank in a fortnight', 'call the bank', '2026-12-16'],
    ['bbq next weekend', 'bbq', '2026-12-12'],
    ['visit gran the day after tomorrow', 'visit gran', '2026-12-04'],
    ['dentist friday morning', 'dentist', '2026-12-04'],
    ['good morning email', 'good morning email', null],
    ['read about tomorrowland', 'read about tomorrowland', null],
    ['fix the mondays playlist', 'fix the mondays playlist', null],
  ])('%s', (input, text, due) => {
    expect(parseTask(input, WED)).toMatchObject({ text, due, list: null })
  })

  // The server reads times the same way: test_tasks.py goes through the same list.
  it.each(times)('times: $said', ({ said, ...found }) => {
    expect(parseTask(said, new Date(2026, 11, 2, 14, 10, 20))).toMatchObject(found)
  })

  // So does test_shopping_list.py.
  it.each(shopping)('shopping: $said', ({ said, text, list }) => {
    expect(parseTask(said, WED)).toMatchObject({ text, list })
  })

  it('puts shopping on the list there is, whatever it is called', () => {
    expect(parseTask('shopping-bread tomorrow', WED, { shopping: 'Groceries' })).toMatchObject({
      text: 'bread',
      list: 'Groceries',
      due: '2026-12-03',
      listSpan: [0, 9],
    })
    expect(parseTask('shopping-bread', WED, { lists: false })).toMatchObject({ text: 'shopping-bread', list: null })
    expect(thingsIn('milk, fish and chips, and eggs')).toEqual(['milk', 'fish and chips', 'eggs'])
  })

  it('picks out a list and where things were', () => {
    const p = parseTask('get eggs #shopping tomorrow', WED)
    expect(p).toMatchObject({ text: 'get eggs', due: '2026-12-03', list: 'shopping', listSpan: [9, 18], dateSpan: [19, 27] })
    expect(parseTask('issue #42', WED).list).toBeNull()
  })

  it('can leave dates alone', () => {
    expect(parseTask('sunday lunch', WED, { dates: false })).toMatchObject({ text: 'sunday lunch', due: null })
  })

  it.each([
    ['water plants every day', 'water plants', '2026-12-02', '1d'],
    ['stand-up weekdays', 'stand-up', '2026-12-02', 'wd'],
    ['bins out every tuesday', 'bins out', '2026-12-08', '1w'],
    ['team call every wednesday', 'team call', '2026-12-02', '1w'],
    ['pay rent on the 1st of every month', 'pay rent', '2027-01-01', '1m'],
    ['pay bills on the 2nd of each month', 'pay bills', '2026-12-02', '1m'],
    ['invoice every month on the 31st', 'invoice', '2026-12-31', '1m'],
    ['yoga every saturday morning', 'yoga', '2026-12-05', '1w'],
    ['pay rent monthly on 1 jan', 'pay rent', '2027-01-01', '1m'],
    ['clean filter every 3 months', 'clean filter', '2026-12-02', '3m'],
    ['payroll every other week fri', 'payroll', '2026-12-04', '2w'],
    ['read everyday carry review', 'read everyday carry review', null, null],
  ])('repeats: %s', (input, text, due, repeat) => {
    expect(parseTask(input, WED)).toMatchObject({ text, due, repeat })
  })

  it('marks where the repeat was', () => {
    expect(parseTask('bins every tuesday #home', WED)).toMatchObject({ repeatSpan: [5, 18], list: 'home' })
  })

  it.each([
    ['buy sun cream', 'buy sun cream', null],
    ['party on sat', 'party', '2026-12-05'],
    ['bins every other tuesday', 'bins', '2026-12-08'],
  ])('day words: %s', (input, text, due) => {
    expect(parseTask(input, WED)).toMatchObject({ text, due })
  })

  it('keeps accents in list names and starts weekday repeats on a weekday', () => {
    expect(parseTask('buy bread #café', WED).list).toBe('café')
    expect(parseTask('stand-up weekdays', new Date(2026, 11, 5)).due).toBe('2026-12-07')
    expect(parseTask('dinner this weekend', new Date(2026, 11, 6)).due).toBe('2026-12-06')
  })
})

it('picks out a priority', () => {
  const p = parseTask('call the bank !1 tomorrow', new Date(2026, 11, 2))
  expect([p.text, p.priority]).toEqual(['call the bank', 1])
  expect(parseTask('buy a p45 form').priority).toBe(0)
})

describe('keeping a priority as text', () => {
  it('leaves "P1" in the task when asked', () => {
    expect(parseTask('Fill in form P1').priority).toBe(1)
    const kept = parseTask('Fill in form P1', new Date(), { priorities: false })
    expect(kept.priority).toBe(0)
    expect(kept.text).toBe('Fill in form P1')
  })
})

describe('lists with spaces in their names', () => {
  const known = ['Home improvements', 'Home', 'Next week stuff']
  it('takes the whole name of a list that exists', () => {
    const p = parseTask('paint the shed #home improvements tomorrow', WED, { known })
    expect(p).toMatchObject({ text: 'paint the shed', list: 'Home improvements', due: '2026-12-03', listSpan: [15, 33] })
    expect(parseTask('fix the tap #home tomorrow', WED, { known })).toMatchObject({ text: 'fix the tap', list: 'Home' })
    expect(parseTask('fix #home-improvements', WED, { known }).list).toBe('Home improvements')
  })
  it("doesn't read a list's name as a date", () => {
    expect(parseTask('plan #next week stuff', WED, { known })).toMatchObject({ text: 'plan', list: 'Next week stuff', due: null })
  })
  it('makes a one-word list when the name is new', () => {
    expect(parseTask('buy paint #garden shed', WED, { known })).toMatchObject({ text: 'buy paint shed', list: 'garden' })
  })
  it('offers the lists that fit while a # word is typed', () => {
    expect(listSuggestions('paint #ho', 9, known)?.names).toEqual(['Home improvements', 'Home'])
    expect(listSuggestions('paint #home i', 13, known)).toMatchObject({ start: 6, names: ['Home improvements'] })
    expect(listSuggestions('paint #home ', 12, known)).toBeNull()
    expect(listSuggestions('paint #home x', 13, known)).toBeNull()
    expect(listSuggestions('paint #gard', 11, known)).toMatchObject({ names: [], typed: 'gard', exact: false })
    expect(listSuggestions('paint the shed', 14, known)).toBeNull()
  })
})
