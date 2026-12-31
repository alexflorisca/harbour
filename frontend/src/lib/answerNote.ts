import { Marked } from 'marked'
import type { AskSource } from '../api'

/**
 * As on the Ask page, an answer may not load pictures or link off-site: a source written by someone else could have
 * talked the AI into an address with words from other notes in it, which a picture would send as the note opens.
 */
const markdown = new Marked({
  gfm: true,
  breaks: false,
  renderer: {
    image: ({ text }) => escape(text),
    link({ href, tokens }) {
      const words = this.parser.parseInline(tokens)
      const to = sameOriginPath(href)
      return to ? `<a href="${escape(to)}">${words}</a>` : words
    },
  },
})

/**
 * An Ask answer as a note's HTML: its Markdown formatted, each [n] a link to the item it cites, and the cited items
 * listed at the end. The answer is written from text anyone could have sent, so any HTML in it stays as text.
 */
export function answerToHtml(answer: string, sources: AskSource[], cited: number[]): string {
  const byN = new Map(sources.map((s) => [s.n, s]))
  const href = (s: AskSource) => (s.source === 'record' ? sameOriginPath(s.link) : `/?item=${s.id}`)
  const safe = answer.replace(/&/g, '&amp;').replace(/</g, '&lt;')
  const linked = safe.replace(/\[(\d+)\](?!\()/g, (whole, n: string) => {
    const s = byN.get(Number(n))
    const to = s && href(s)
    return to ? `[[${n}]](${to})` : whole
  })
  const body = markdown.parse(linked, { async: false })
  const listed = cited.map((n) => byN.get(n)).filter((s): s is AskSource => !!s)
  if (!listed.length) return body
  const items = listed
    .map((s) => {
      const to = href(s)
      const title = escape(s.title || 'Untitled')
      return `<li><p>${s.n}. ${to ? `<a href="${escape(to)}">${title}</a>` : title}</p></li>`
    })
    .join('')
  return `${body}<p><strong>Sources</strong></p><ul>${items}</ul>`
}

function sameOriginPath(link: string | null | undefined): string | null {
  return link && /^\/(?![/\\])/.test(link) ? link : null
}

function escape(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
}
