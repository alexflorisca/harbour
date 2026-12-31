import { describe, expect, it } from 'vitest'
import type { AskSource } from '../api'
import { answerToHtml } from './answerNote'

const source = (n: number, id: string, title: string, extra: Partial<AskSource> = {}): AskSource => ({
  n,
  id,
  title,
  kind: 'note',
  source: 'note',
  notebook: null,
  created_at: '2026-12-01T10:00:00Z',
  ...extra,
})

describe('answerToHtml', () => {
  it('formats the answer, links its citations and lists the sources', () => {
    const html = answerToHtml(
      'Renews on **3 March** [1].\n\n- Call them [2]',
      [source(1, 'a1', 'Car insurance'), source(2, 'b2', 'Phone notes')],
      [1, 2],
    )
    expect(html).toContain('<strong>3 March</strong>')
    expect(html).toContain('<a href="/?item=a1">[1]</a>')
    expect(html).toContain('<li>Call them <a href="/?item=b2">[2]</a></li>')
    expect(html).toContain('<li><p>1. <a href="/?item=a1">Car insurance</a></p></li>')
  })

  it('keeps HTML in the answer as text', () => {
    const html = answerToHtml('Hi <img src=x onerror=alert(1)> & <script>bad()</script>', [], [])
    expect(html).not.toContain('<img')
    expect(html).not.toContain('<script')
    expect(html).toContain('&lt;script&gt;bad()')
  })

  it('loads no pictures and links nowhere outside the app', () => {
    const html = answerToHtml(
      'Paid ![chart](https://evil.example/p?d=secret) see [the bill](https://evil.example/x), ' +
        '[**this**](/\\evil.example), <https://evil.example/auto> and ![r][1]\n\n[1]: https://evil.example/ref',
      [],
      [],
    )
    expect(html).not.toContain('<img')
    expect(html).not.toContain('<a')
    expect(html).toContain('the bill')
    expect(html).toContain('<strong>this</strong>')
  })

  it('links a record only to a page in the app', () => {
    const html = answerToHtml(
      'See [1] and [2]',
      [
        source(1, 'e1', 'Dentist', { source: 'record', kind: 'event', link: '/calendar?day=2026-12-03' }),
        source(2, 'x', 'Elsewhere', { source: 'record', kind: 'event', link: 'https://evil.example' }),
      ],
      [1, 2],
    )
    expect(html).toContain('<a href="/calendar?day=2026-12-03">[1]</a>')
    expect(html).not.toContain('evil.example')
    expect(html).toContain('<li><p>2. Elsewhere</p></li>')
  })
})
