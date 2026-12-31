import { useState, type UIEvent } from 'react'

/**
 * Header hairline that appears once content scrolls beneath it on phones, as iOS does with large titles.
 * Desktop keeps the hairline at all times.
 */
export function useScrolledHairline() {
  const [scrolled, setScrolled] = useState(false)
  return {
    scrolled,
    hairline: scrolled ? 'border-b border-line/70 md:border-line' : 'border-b border-transparent md:border-line',
    onScroll: (e: UIEvent<HTMLElement>) => setScrolled(e.currentTarget.scrollTop > 4),
  }
}
