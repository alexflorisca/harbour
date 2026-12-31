import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import { hitRegex } from './format'

const NAME = 'search-hit'
const CURRENT = 'search-current'

export interface SearchHits {
  count: number
  /** Which hit is showing, from 0. */
  index: number
  go: (step: number) => void
  clear: () => void
}

/**
 * When an item is opened from a search, highlights the search words in its note text and scrolls to the first hit
 * (in the note, or a <mark> in document text). Notes use the CSS Custom Highlight API, so the editor's content is
 * never changed; the highlights clear once you start typing. `go` steps through the hits.
 */
export function useSearchHits(container: RefObject<HTMLElement | null>, query: string, key: unknown): SearchHits {
  const ranges = useRef<Range[]>([])
  const at = useRef(0)
  const [count, setCount] = useState(0)
  const [index, setIndex] = useState(0)
  const supported = typeof CSS !== 'undefined' && 'highlights' in CSS

  const show = useCallback(
    (i: number) => {
      const r = ranges.current[i]
      if (!r) return
      at.current = i
      setIndex(i)
      if (supported) CSS.highlights.set(CURRENT, new Highlight(r))
      r.startContainer.parentElement?.scrollIntoView({ block: 'center', behavior: 'smooth' })
    },
    [supported],
  )

  const clear = useCallback(() => {
    ranges.current = []
    setCount(0)
    if (supported) {
      CSS.highlights.delete(NAME)
      CSS.highlights.delete(CURRENT)
    }
  }, [supported])

  useEffect(() => {
    const root = container.current
    const re = hitRegex(query)
    if (!root || !re) return
    // Wait for the editor and document text to render.
    const timer = setTimeout(() => {
      const found: Range[] = []
      const editor = root.querySelector('.ProseMirror')
      if (editor && supported) {
        const walker = document.createTreeWalker(editor, NodeFilter.SHOW_TEXT)
        for (let node = walker.nextNode(); node && found.length < 500; node = walker.nextNode()) {
          for (const m of (node.textContent ?? '').matchAll(new RegExp(re.source, re.flags))) {
            const r = document.createRange()
            r.setStart(node, m.index!)
            r.setEnd(node, m.index! + m[0].length)
            found.push(r)
          }
        }
      }
      for (const mark of root.querySelectorAll('mark')) {
        const r = document.createRange()
        r.selectNodeContents(mark)
        found.push(r)
      }
      found.sort((a, b) => a.compareBoundaryPoints(Range.START_TO_START, b))
      ranges.current = found
      setCount(found.length)
      if (supported && found.length) CSS.highlights.set(NAME, new Highlight(...found))
      show(0)
    }, 300)
    root.addEventListener('input', clear, { once: true })
    return () => {
      clearTimeout(timer)
      root.removeEventListener('input', clear)
      clear()
    }
  }, [container, query, key, supported, show, clear])

  const go = useCallback(
    (step: number) => {
      const n = ranges.current.length
      if (n) show((at.current + step + n) % n)
    },
    [show],
  )

  return { count, index, go, clear }
}
