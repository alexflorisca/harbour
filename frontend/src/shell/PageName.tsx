import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { topmost } from '../lib/rows'

const LOOK_MS = 150
const LOOKS = 20

const shown = (el: Element) => !el.closest('[inert]') && el.checkVisibility({ visibilityProperty: true })

/** What the page in view is called: the open note's title, or else the page's heading. */
function pageName(noteOpen: boolean): string {
  const find = (what: string) => [...document.querySelectorAll<HTMLElement>(`[data-stage] ${what}`)].find(shown)
  const note = noteOpen ? find('[data-note-title]') : undefined
  const words = note instanceof HTMLTextAreaElement ? note.value || 'Untitled' : note?.textContent
  return (words || find('h1')?.textContent || '').trim()
}

/**
 * Names the browser's tab after the page, and tells someone using a screen reader when another page has opened, which
 * nothing else would: the address changes without the page being loaded.
 */
export function PageName() {
  const { pathname, search } = useLocation()
  const item = new URLSearchParams(search).get('item')
  const place = pathname + (item ? `?${item}` : '')
  const [said, setSaid] = useState('')
  const opened = useRef(place)
  useEffect(() => {
    let looks = 0
    // The last page may still be there while the next one is built.
    const old = opened.current === place ? null : document.title
    const timer = setInterval(() => {
      const name = pageName(!!item)
      const title = name ? `${name} · Harbour` : 'Harbour'
      if ((!name || title === old) && ++looks < LOOKS) return
      clearInterval(timer)
      document.title = title
      // What is open over the page is what's being read.
      if (opened.current !== place && !topmost()) setSaid(name)
      opened.current = place
    }, LOOK_MS)
    return () => clearInterval(timer)
  }, [place, item])
  return (
    <p role="status" className="sr-only">
      {said}
    </p>
  )
}

/** The first thing Tab comes to: a way past the sidebar. */
export function SkipToPage() {
  const go = () => {
    const page = [...document.querySelectorAll<HTMLElement>('[data-stage] main, [data-stage] [data-page]')].find(shown)
    if (!page) return
    page.tabIndex = -1
    page.focus({ preventScroll: true })
  }
  return (
    <button onClick={go} className="btn-primary sr-only focus-visible:not-sr-only focus-visible:fixed! focus-visible:top-3 focus-visible:left-3 focus-visible:z-50 focus-visible:px-4! focus-visible:py-2!">
      Skip to the page
    </button>
  )
}
