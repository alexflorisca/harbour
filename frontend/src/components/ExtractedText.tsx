import { useMemo, useState } from 'react'
import Markdown, { defaultUrlTransform } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Highlight, hitRegex } from '../lib/format'
import { phoneUrl, rehypePhones, type HastNode } from '../lib/rehypePhones'
import { DriveText } from './DriveText'

/** Rehype plugin that wraps search words in <mark> inside rendered Markdown text. */
function rehypeHighlight(query: string) {
  return () => (tree: HastNode) => {
    const re = hitRegex(query)
    if (!re) return
    const walk = (node: HastNode) => {
      if (!node.children) return
      node.children = node.children.flatMap((child) => {
        if (child.type !== 'text' || !child.value) {
          walk(child)
          return [child]
        }
        // split() with a capture group alternates: non-match, match, non-match, ...
        const parts = child.value.split(re)
        if (parts.length === 1) return [child]
        return parts.flatMap((p, i): HastNode[] => {
          if (!p) return []
          if (i % 2 === 1) return [{ type: 'element', tagName: 'mark', properties: {}, children: [{ type: 'text', value: p }] }]
          return [{ type: 'text', value: p }]
        })
      })
    }
    walk(tree)
  }
}

// A book-length document drawn whole takes seconds and holds the page; it's shown a part at a time instead.
const PART_CHARS = 50_000

/** Where to cut `text` to show about `chars` of it: at a paragraph break, so a table or list isn't split. */
function cutAt(text: string, chars: number) {
  if (text.length <= chars) return text.length
  const end = text.indexOf('\n\n', chars)
  return end === -1 ? text.length : end
}

/**
 * Show a document's text: the formatted Markdown from layout analysis when there is one, with a switch to the raw
 * OCR text that search runs on.
 */
export default function ExtractedText({ markdown, text, query }: { markdown: string; text: string; query: string }) {
  const [raw, setRaw] = useState(false)
  const showMarkdown = markdown.trim() && !raw
  const full = showMarkdown ? markdown.replace(/<!--[\s\S]*?-->/g, '') : text
  // Enough to include the first search hit, so it can be scrolled to.
  const firstHit = useMemo(() => {
    const re = hitRegex(query)
    return re ? full.search(re) : -1
  }, [full, query])
  const [parts, setParts] = useState(1)
  const end = cutAt(full, Math.max(parts * PART_CHARS, firstHit + 2000))
  const shown = full.slice(0, end)
  return (
    <div>
      {markdown.trim() && (
        <div className="mb-3 flex gap-1 text-xs">
          <button
            onClick={() => setRaw(false)}
            className={`rounded-lg px-2 py-1 ${!raw ? 'bg-raised font-medium text-ink' : 'text-faint hover:text-ink'}`}
          >
            Formatted
          </button>
          <button
            onClick={() => setRaw(true)}
            className={`rounded-lg px-2 py-1 ${raw ? 'bg-raised font-medium text-ink' : 'text-faint hover:text-ink'}`}
          >
            Plain text
          </button>
        </div>
      )}
      {showMarkdown ? (
        <div className="prose prose-sm prose-zinc max-w-none dark:prose-invert prose-headings:tracking-tight prose-table:text-[0.8125rem] prose-th:bg-raised prose-th:px-2 prose-td:px-2 [&_table]:block [&_table]:overflow-x-auto">
          <Markdown
            remarkPlugins={[remarkGfm]}
            rehypePlugins={[rehypePhones, rehypeHighlight(query)]}
            urlTransform={phoneUrl(defaultUrlTransform)}
            components={{
              a: ({ children, href, className }) => (
                <a href={href} className={className}>
                  {typeof children === 'string' ? <DriveText text={children} /> : children}
                </a>
              ),
            }}
          >
            {shown}
          </Markdown>
        </div>
      ) : (
        <pre className="font-sans text-sm leading-relaxed whitespace-pre-wrap text-muted">
          <Highlight text={shown} query={query} phones />
        </pre>
      )}
      {end < full.length && (
        <button onClick={() => setParts(Math.floor(end / PART_CHARS) + 1)} className="btn-soft btn-small mt-4">
          Show more ({Math.round(((full.length - end) / full.length) * 100)}% left)
        </button>
      )}
    </div>
  )
}
