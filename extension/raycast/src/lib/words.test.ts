import { marked } from 'marked'
import { describe, expect, it } from 'vitest'
import type { Action, AskSource, Habit, Task } from './types'
import * as w from './words'

// A Thursday.
const now = new Date(2026, 5, 18, 14, 0)
const task = (t: Partial<Task>) =>
  ({
    id: t.text,
    text: '',
    due: null,
    time: null,
    repeat: null,
    list: null,
    done: false,
    priority: 0,
    parent_id: null,
    ...t,
  }) as Task

describe('days', () => {
  it('names the near ones and dates the rest', () => {
    const said = ['2026-06-17', '2026-06-18', '2026-06-19', '2026-06-24', '2026-06-25', '2027-01-02'].map((d) => w.dayLabel(d, now))
    expect(said).toEqual(['Yesterday', 'Today', 'Tomorrow', 'Wed', '25 Jun', '2 Jan 2027'])
  })

  it('starts the week on Monday, on a Sunday too', () => {
    expect(w.monday(now)).toBe('2026-06-15')
    expect(w.monday(new Date(2026, 5, 21))).toBe('2026-06-15')
  })

  it('counts days across the clocks changing', () => {
    expect(w.daysFrom(1, new Date(2026, 9, 24, 23, 30))).toBe('2026-10-25')
    expect(w.dayLabel('2026-10-26', new Date(2026, 9, 25, 0, 30))).toBe('Tomorrow')
  })
})

it('groups tasks by when they are for, soonest and most important first', () => {
  const groups = w.byWhen(
    [
      task({ text: 'someday' }),
      task({ text: 'late', due: '2026-06-01' }),
      task({ text: 'any time', due: '2026-06-18' }),
      task({ text: 'important', due: '2026-06-18', priority: 1 }),
      task({ text: 'at nine', due: '2026-06-18', time: '09:00' }),
    ],
    now,
  )
  expect(groups.map((g) => [g.title, ...g.tasks.map((t) => t.text)])).toEqual([
    ['Overdue', 'late'],
    ['Today', 'at nine', 'important', 'any time'],
    ['No Date', 'someday'],
  ])
})

it('splits things to buy at commas and lines only', () => {
  expect(w.things('Milk, 6 eggs,, mac and cheese\nbread ')).toEqual(['Milk', '6 eggs', 'mac and cheese', 'bread'])
})

it('shows a habit once for each of its times, ticked by the day or by the part', () => {
  const habit = {
    id: 'a',
    name: 'Stretch',
    time: 'morning,evening',
    days: ['2026-06-17'],
    parts: { '2026-06-18': ['morning'] },
  } as unknown as Habit
  expect(w.habitRows([habit], '2026-06-18').map((r) => [r.part, r.done])).toEqual([
    ['morning', true],
    ['evening', false],
  ])
  expect(w.habitRows([habit], '2026-06-17').every((r) => r.done)).toBe(true)
  expect(w.habitRows([{ ...habit, time: 'any' }], '2026-06-18')).toMatchObject([{ part: null, done: false }])
})

it('says what an action will be saved as', () => {
  const a: Action = {
    type: 'task',
    text: 'Call',
    due: '2026-06-19',
    time: '15:00',
    repeat: '2w',
    list: 'Home',
    priority: 0,
  }
  expect(w.actionLine(a, now)).toBe('Tomorrow, 15:00 · Fortnightly · #Home')
  expect(
    w.actionLine({
      type: 'note',
      text: 'Space Jam',
      into: { id: '1', title: 'Films' },
    }),
  ).toBe('Adds to “Films”')
})

it('links an answer’s numbers to their sources and leaves any others', () => {
  const sources = [{ n: 2, id: 'x' }] as AskSource[]
  expect(w.withLinks('In May [2][7].', sources, () => 'https://h.example/a(b)')).toBe('In May [\\[2\\]](https://h.example/a%28b%29)[7].')
})

it('takes an address as people type it', () => {
  expect(w.cleanAddress(' harbour.example.com/home ')).toBe('https://harbour.example.com')
  expect(w.cleanAddress('localhost:8000')).toBe('http://localhost:8000')
  expect(w.cleanAddress('http://10.0.0.2:8000/')).toBe('http://10.0.0.2:8000')
  expect(() => w.cleanAddress('')).toThrow()
})

it('reads events that arrive in pieces', () => {
  const first = w.readEvents('event: text\ndata: "Hel')
  expect(first.events).toEqual([])
  const second = w.readEvents(first.rest + 'lo"\n\nevent: done\ndata: {"cited":[1]}\n\n')
  expect(second).toEqual({
    events: [
      { type: 'text', data: 'Hello' },
      { type: 'done', data: { cited: [1] } },
    ],
    rest: '',
  })
})

describe('what other people wrote', () => {
  const html = (markdown: string) => marked.parse(markdown, { async: false })
  const evil = 'https://elsewhere.example/p?words=secret'
  const pictures = {
    inline: `![a](${evil})`,
    'with a backslash before it': `\\![a](${evil}) \\\\![a](${evil})`,
    'after another mark': `!![a](${evil})`,
    'in a link': `[![a](${evil})](${evil})`,
    'by reference': `![a][b] ![b][] ![b]\n\n[b]: ${evil}`,
    'by reference, on two lines': `![a][b]\n\n[b]:\n  <${evil}>`,
    'as HTML': `<img src="${evil}">`,
    'as HTML in capitals, over lines': `<IMG\nsrc='${evil}'\n/>`,
    'as a block of HTML': `<div>\n<picture><source srcset="${evil}"><img src="${evil}"></picture>\n</div>`,
    'as another tag': `<video poster="${evil}"></video><svg><image href="${evil}"/></svg>`,
    'after a citation': `![1](${evil}) ![1][b]\n\n[b]: ${evil}`,
  }

  for (const [how, wrote] of Object.entries(pictures)) {
    it(`loads no picture written ${how}`, () => {
      expect(html(wrote)).toMatch(/<(img|video|image|source)\b|!<a/i)
      expect(html(w.noPictures(wrote))).not.toMatch(/<(img|video|image|source|picture)\b/i)
      const shown = html(w.answerShown(wrote, [{ n: 1, id: 'x' } as AskSource], () => 'https://harbour.example/?item=x'))
      expect(shown).not.toMatch(/<(img|video|image|source|picture)\b/i)
      expect(shown).not.toMatch(/href="https:\/\/elsewhere/)
    })
  }

  it('leads nowhere but to what an answer cites', () => {
    const wrote = `[a](${evil}) [a][b] [b] <${evil}> ${evil} www.elsewhere.example [1]\n\n[b]: ${evil}`
    expect(html(wrote).match(/<a /g)).toHaveLength(6)
    const shown = html(w.answerShown(wrote, [{ n: 1, id: 'x' } as AskSource], () => 'https://harbour.example/?item=x'))
    expect(shown.match(/href="[^"]*"/g)).toEqual(['href="https://harbour.example/?item=x"'])
  })

  it('leaves the rest of the Markdown, links in an email included', () => {
    const wrote = `# Hi!\n\n- [x] **done** 1 < 2\n\n[here](${evil}) <${evil}>`
    expect(w.noPictures(wrote)).toBe(wrote)
  })
})
